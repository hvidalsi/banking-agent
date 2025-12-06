from typing import Any, Optional

from pydantic import BaseModel, Field


class AgentServiceConfig(BaseModel):
    """Configuration for agent service"""

    default_model: str = Field(..., description="Default LLM model")
    default_temperature: str = Field(..., description="Default LLM Temperature")


class UserQueryRequest(BaseModel):
    """Request to process a query with the ReAct agent"""

    query: str = Field(..., description="User query to process")
    thread_id: str = Field(None, description="Session ID for memory continuity")
    resume: Optional[Any] = None
