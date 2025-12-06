import uuid
from typing import Optional

from ag_ui.core import (
    BaseEvent,
    EventType,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI

# from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, Interrupt

from core.config import settings
from core.globals import get_mcp_manager, get_memory_manager
from core.logger import setup_logger
from models.agent_models import AgentServiceConfig, RunInterrupedEvent
from services.middleware_service import ToolSummaryMiddleware
from utils.prompts import APPROVAL_REJECT_PROMPT, SYSTEM_PROMPT, TOOL_MIDDLEWARE_PROMPT

logger = setup_logger(__name__)



class AgentService:
    def __init__(self, config: Optional[AgentServiceConfig] = None):
        if config:
            self.config = config
        else:
            self.config = AgentServiceConfig(
                default_model=settings.default_model,
                default_temperature=settings.default_temperature,
            )
        self.llm = ChatOpenAI(
            model=self.config.default_model,
            temperature=self.config.default_temperature,
        )
        self.chat_agent = self.create_chat_agent()

    def create_chat_agent(self):
        mcp_manager = get_mcp_manager()
        memory_manager = get_memory_manager()
        global_checkpointer = memory_manager.get_global_checkpointer()
        mcp_tools = mcp_manager.get_avail_langchain_tools()
        chat_agent = create_agent(
            self.llm,
            tools=mcp_tools,
            middleware=[
                ToolSummaryMiddleware(
                    llm=self.llm,
                ),
                HumanInTheLoopMiddleware(
                    interrupt_on={
                        "make_transfer": {
                            "allowed_decisions": ["approve", "reject"],
                        },
                    },
                ),
            ],
            checkpointer=global_checkpointer,
            system_prompt=SYSTEM_PROMPT,
        )
        return chat_agent

    def tool_summary_message(self, tool_name: str, description: str, args: dict) -> str:
        # Creamos prompt para el resumen
        system_prompt = TOOL_MIDDLEWARE_PROMPT
        human_prompt = (
            f"Herramienta: {tool_name}\nDescripción: {description}\nArgumentos: {args}"
        )
        # Generamos el resumen con el modelo
        summary_response = self.llm.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=human_prompt),
            ]
        )
        # Insertamos el mensaje del resumen como si fuera salida del asistente
        summary_text = getattr(summary_response, "content", str(summary_response))
        return summary_text

    def aproval_reject_analysis(self, message: str) -> str:
        response = self.llm.invoke(
            [
                SystemMessage(content=APPROVAL_REJECT_PROMPT),
                HumanMessage(content=message),
            ]
        )
        if not response.content or response.content == "":
            return "reject"

        return response.content

    # --- Funciones auxiliares para enviar mensajes ---
    async def send_ai_message(self, chunk_message: AIMessage, message_id: str):
        """Imprime mensajes del asistente."""
        content = chunk_message.content_blocks[0]
        if content["type"] == "text":
            logger.info(f"Asistente: {content['text']}\n")
            yield TextMessageContentEvent(
                type=EventType.TEXT_MESSAGE_CONTENT,
                message_id=message_id,
                delta=content["text"],
            )

        elif content["type"] == "tool_call":
            logger.info(f"Tool: {content['name']}\n   Args: {content['args']}\n")
            yield ToolCallStartEvent(
                type=EventType.TOOL_CALL_START,
                tool_call_id=content["id"],
                tool_call_name=content["name"],
            )
            yield ToolCallArgsEvent(
                type=EventType.TOOL_CALL_ARGS,
                tool_call_id=content["id"],
                delta=str(content["args"]),
            )
            yield ToolCallEndEvent(
                type=EventType.TOOL_CALL_END,
                tool_call_id=content["id"],
            )

    async def send_tool_message(self, chunk_message: ToolMessage, message_id: str):
        """Imprime mensajes provenientes de herramientas."""
        content = chunk_message.content_blocks[0]
        if content["type"] == "text":
            yield ToolCallResultEvent(
                type=EventType.TOOL_CALL_RESULT,
                tool_call_id=chunk_message.id,
                message_id=message_id,
                content=content["text"],
            )
            logger.info(f"Tool Result: {content['text']}\n")

    async def process_stream(
        self,
        user_input,
        thread_id: str,
        run_id=None,
        message_id=None,
        resume=False,
    ):
        """Procesa el flujo de mensajes y maneja posibles interrupciones."""
        aprove_reject_msg = user_input
        if resume:
            aprove_reject_msg = self.aproval_reject_analysis(user_input)

        if not run_id:
            run_id = str(uuid.uuid4())
            yield RunStartedEvent(
                type=EventType.RUN_STARTED, thread_id=thread_id, run_id=run_id
            )

        if not message_id:
            message_id = str(uuid.uuid4())

            yield TextMessageStartEvent(
                type=EventType.TEXT_MESSAGE_START,
                message_id=message_id,
                role="assistant",
            )
        if not resume:
            messages = [HumanMessage(content=user_input)]
            stream = self.chat_agent.astream(
                {"messages": messages},
                config={"thread_id": thread_id},
                stream_mode="updates",
            )
        else:
            stream = self.chat_agent.astream(
                Command(resume={"decisions": [{"type": aprove_reject_msg}]}),
                config={"thread_id": thread_id},
                stream_mode="updates",
            )

        async for chunk in stream:
            for step, data in chunk.items():
                if not data:
                    continue

                if isinstance(data, dict) and len(data["messages"]) > 0:
                    message = data["messages"][-1]
                    if isinstance(message, AIMessage):
                        async for event in self.send_ai_message(message, message_id):
                            yield event
                    elif isinstance(message, ToolMessage):
                        async for event in self.send_tool_message(message, message_id):
                            yield event

                elif isinstance(data, tuple) and isinstance(data[0], Interrupt):
                    action_requests = data[0].value["action_requests"][0]
                    allowed_decisions = data[0].value["review_configs"][0][
                        "allowed_decisions"
                    ]
                    tool_name = action_requests["name"]
                    description = action_requests["description"]
                    args = action_requests["args"]
                    # Se genera mensaje de resumen de las tools a ejecutar
                    summary_tool_message = self.tool_summary_message(
                        tool_name, description, args
                    )
                    if allowed_decisions == ["approve"]:
                        # Toools que se aprueban de manera automatica
                        yield TextMessageContentEvent(
                            type=EventType.TEXT_MESSAGE_CONTENT,
                            message_id=message_id,
                            delta=summary_tool_message,
                        )
                        # Se continua con el proceso normal
                        async for event in self.process_stream(
                            "approve", thread_id, False, run_id, message_id, True
                        ):
                            yield event
                        return
                    else:
                        yield TextMessageContentEvent(
                            type=EventType.TEXT_MESSAGE_CONTENT,
                            message_id=message_id,
                            delta=summary_tool_message,
                        )

                        yield TextMessageEndEvent(
                            type=EventType.TEXT_MESSAGE_END, message_id=message_id
                        )

                        # Send run finished event with interrupt indication
                        yield RunInterrupedEvent(
                            type="RUN_INTERRUPTED", thread_id=thread_id, run_id=run_id
                        )

                        # Aqui finalizar todo
                        return
        yield TextMessageEndEvent(
            type=EventType.TEXT_MESSAGE_END, message_id=message_id
        )
        yield RunFinishedEvent(
            type=EventType.RUN_FINISHED, thread_id=thread_id, run_id=run_id
        )

    # async def resume_agent(
    #     self,
    #     user_input: str,
    #     thread_id: str,
    #     need_convert_input=True,
    #     run_id=None,
    #     message_id=None,
    # ):
    #     aprove_reject_msg = user_input
    #     if need_convert_input:
    #         aprove_reject_msg = self.aproval_reject_analysis(user_input)

    #     processed_any = False
    #     if not run_id:
    #         run_id = str(uuid.uuid4())
    #         yield RunStartedEvent(
    #             type=EventType.RUN_STARTED, thread_id=thread_id, run_id=run_id
    #         )

    #     if not message_id:
    #         message_id = str(uuid.uuid4())

    #         yield TextMessageStartEvent(
    #             type=EventType.TEXT_MESSAGE_START,
    #             message_id=message_id,
    #             role="assistant",
    #         )

    #     stream = self.chat_agent.astream(
    #         Command(resume={"decisions": [{"type": aprove_reject_msg}]}),
    #         config={"thread_id": thread_id},
    #         stream_mode="updates",
    #     )
    #     async for chunk in stream:
    #         processed_any = True
    #         for step, data in chunk.items():
    #             if not data:
    #                 continue
    #             message = data["messages"][-1]
    #             if isinstance(message, AIMessage):
    #                 async for event in self.send_ai_message(message, message_id):
    #                     yield event
    #             elif isinstance(message, ToolMessage):
    #                 async for event in self.send_tool_message(message, message_id):
    #                     yield event
    #     if not processed_any:
    #         yield TextMessageContentEvent(
    #             type=EventType.TEXT_MESSAGE_CONTENT,
    #             message_id=message_id,
    #             delta="No se generó ninguna respuesta del agente.\n",
    #         )
    #     yield TextMessageEndEvent(
    #         type=EventType.TEXT_MESSAGE_END, message_id=message_id
    #     )
    #     yield RunFinishedEvent(
    #         type=EventType.RUN_FINISHED, thread_id=thread_id, run_id=run_id
    #     )
