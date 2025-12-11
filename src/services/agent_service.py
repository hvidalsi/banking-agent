import uuid
from typing import AsyncGenerator, Dict, Optional

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    EventType,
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
from langchain.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.types import Command, Interrupt

from core.config import settings
from core.globals import get_mcp_manager, get_memory_manager
from core.logger import setup_logger
from models.agent_models import AgentServiceConfig
from utils.prompts import APPROVAL_REJECT_PROMPT, SYSTEM_PROMPT, TOOL_MIDDLEWARE_PROMPT

logger = setup_logger(__name__)


class AgentService:
    """Servicio encargado de gestionar el ciclo de vida y ejecución de un agente bancario."""

    def __init__(self, config: Optional[AgentServiceConfig] = None):
        self.config = config or AgentServiceConfig(
            default_model=settings.default_model,
            default_temperature=settings.default_temperature,
        )
        self.llm = self._create_llm()
        self.chat_agent = self._create_chat_agent()

    # -------------------------------------------------------------------------
    # Inicialización del modelo y agente
    # -------------------------------------------------------------------------
    def _create_llm(self) -> ChatOpenAI:
        """Crea y configura el modelo de lenguaje."""
        return ChatOpenAI(
            model=self.config.default_model,
            temperature=self.config.default_temperature,
        )

    def _create_chat_agent(self):
        """Crea el agente con sus herramientas y middlewares."""
        mcp_manager = get_mcp_manager()
        memory_manager = get_memory_manager()

        return create_agent(
            self.llm,
            tools=mcp_manager.get_avail_langchain_tools(),
            middleware=[
                HumanInTheLoopMiddleware(
                    interrupt_on={
                        "make_transfer": {"allowed_decisions": ["approve", "reject"]},
                    },
                ),
            ],
            checkpointer=memory_manager.get_global_checkpointer(),
            system_prompt=SYSTEM_PROMPT,
        )

    # -------------------------------------------------------------------------
    # Prompts y decisiones
    # -------------------------------------------------------------------------
    def _generate_tool_summary(
        self, tool_name: str, description: str, args: dict
    ) -> str:
        """Genera un resumen con el LLM sobre la herramienta a ejecutar."""
        summary = self.llm.invoke(
            [
                SystemMessage(content=TOOL_MIDDLEWARE_PROMPT),
                HumanMessage(
                    content=f"Herramienta: {tool_name}\nDescripción: {description}\nArgumentos: {args}"
                ),
            ]
        )
        return getattr(summary, "content", str(summary))

    # -------------------------------------------------------------------------
    # Analisis de respuestas (Mensajes de aprobación/rechazo)
    # -------------------------------------------------------------------------
    def _analyze_approval_response(self, message: str) -> str:
        """Determina si el mensaje del usuario es de aprobación o rechazo."""
        response = self.llm.invoke(
            [
                SystemMessage(content=APPROVAL_REJECT_PROMPT),
                HumanMessage(content=message),
            ]
        )
        return response.content.strip().lower() if response.content else "reject"

    # -------------------------------------------------------------------------
    # Handlers de mensajes
    # -------------------------------------------------------------------------
    async def _handle_ai_message(self, message: AIMessage, message_id: str):
        """Procesa mensajes generados por el asistente."""
        for content in message.content_blocks:
            if content["type"] == "text":
                logger.info(f"Asistente: {content['text']}")
                yield TextMessageContentEvent(
                    type=EventType.TEXT_MESSAGE_CONTENT,
                    message_id=message_id,
                    delta=content["text"],
                )

            elif content["type"] == "tool_call":
                logger.info(f"Tool Call: {content['name']} Args: {content['args']}")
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

    # -------------------------------------------------------------------------
    # Handlers de mensajes de herramientas
    # -------------------------------------------------------------------------

    async def _handle_tool_message(self, message: ToolMessage, message_id: str):
        """Procesa mensajes de herramientas (outputs)."""
        for content in message.content_blocks:
            if content["type"] == "text":
                logger.info(f"Tool Result: {content['text']}")
                yield ToolCallResultEvent(
                    type=EventType.TOOL_CALL_RESULT,
                    tool_call_id=message.id,
                    message_id=message_id,
                    content=content["text"],
                )

    # -------------------------------------------------------------------------
    # Flujo principal
    # -------------------------------------------------------------------------
    async def process_stream(
        self,
        user_input: str,
        thread_id: str,
        resume: Dict[str, str] = None,
    ) -> AsyncGenerator[BaseEvent, None]:
        """
        Procesa el flujo de mensajes del agente, manejando interrupciones,
        aprobaciones y resultados en tiempo real.
        """
        try:
            decision = self._analyze_approval_response(user_input) if resume else None

            run_id = resume["run_id"] if resume else str(uuid.uuid4())
            message_id = resume["message_id"] if resume else str(uuid.uuid4())

            yield RunStartedEvent(
                type=EventType.RUN_STARTED, thread_id=thread_id, run_id=run_id
            )
            yield TextMessageStartEvent(
                type=EventType.TEXT_MESSAGE_START,
                message_id=message_id,
                role="assistant",
            )

            stream_input = (
                Command(resume={"decisions": [{"type": decision}]})
                if resume
                else {"messages": [HumanMessage(content=user_input)]}
            )

            stream = self.chat_agent.astream(
                stream_input,
                config={"thread_id": thread_id},
                stream_mode="updates",
            )

            async for chunk in stream:
                for _, data in chunk.items():
                    if not data:
                        continue
                    # --- Mensaje normal ---
                    if isinstance(data, dict) and data.get("messages"):
                        message = data["messages"][-1]
                        handler = (
                            self._handle_ai_message
                            if isinstance(message, AIMessage)
                            else self._handle_tool_message
                            if isinstance(message, ToolMessage)
                            else None
                        )
                        if handler:
                            async for event in handler(message, message_id):
                                yield event

                    # --- Interrupción (requiere aprobación) ---
                    elif isinstance(data, tuple) and isinstance(data[0], Interrupt):
                        async for event in self._handle_interrupt(
                            data[0], thread_id, run_id, message_id
                        ):
                            yield event
                        return  # detener flujo tras la interrupción

            yield TextMessageEndEvent(
                type=EventType.TEXT_MESSAGE_END, message_id=message_id
            )
            yield RunFinishedEvent(
                type=EventType.RUN_FINISHED, thread_id=thread_id, run_id=run_id
            )

        except Exception as e:
            logger.exception("Error durante la ejecución del agente:")
            yield RunErrorEvent(
                type=EventType.RUN_ERROR,
                message=str(e),
                thread_id=thread_id,
                run_id=run_id or "unknown",
            )

    # -------------------------------------------------------------------------
    # Manejo de interrupciones
    # -------------------------------------------------------------------------
    async def _handle_interrupt(
        self, interrupt: Interrupt, thread_id: str, run_id: str, message_id: str
    ) -> AsyncGenerator[BaseEvent, None]:
        """Gestiona los eventos de interrupción y solicitudes de aprobación."""
        action = interrupt.value["action_requests"][0]
        allowed = interrupt.value["review_configs"][0]["allowed_decisions"]

        tool_name = action["name"]
        description = action["description"]
        args = action["args"]

        summary = self._generate_tool_summary(tool_name, description, args)

        yield TextMessageContentEvent(
            type=EventType.TEXT_MESSAGE_CONTENT,
            message_id=message_id,
            delta=summary,
        )

        if allowed == ["approve"]:
            # Auto aprobación
            async for event in self.process_stream(
                "approve", thread_id, resume=True, run_id=run_id, message_id=message_id
            ):
                yield event
        else:
            yield TextMessageEndEvent(
                type=EventType.TEXT_MESSAGE_END, message_id=message_id
            )
            yield CustomEvent(
                type=EventType.CUSTOM,
                name="RUN_INTERRUPTED_EVENT",
                value={"message_id": message_id, "run_id": run_id},
            )
