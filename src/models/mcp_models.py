from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel, Field, create_model


class MCPServerConfig(BaseModel):
    """Standard MCP server configuration"""

    enabled: bool = True
    url: str
    type: str = "streamable-http"
    alwaysAllow: Optional[List[str]] = None
    headers: Optional[Dict[str, str]] = None


class MCPConfiguration(BaseModel):
    """Standard MCP configuration"""

    mcpServers: Dict[str, MCPServerConfig] = Field(default_factory=dict)


class MCPTool(BaseModel):
    """Represents an MCP tool/function"""

    name: str
    description: Optional[str] = None
    parameters: Dict[str, Any] = Field(default_factory=dict)
    server_name: str
    server_url: str

    def build_args_schema(self) -> Optional[Type[BaseModel]]:
        """
        Build a dynamic Pydantic model from the MCP tool's parameter schema.

        Returns:
            A dynamically created Pydantic model class representing the tool's arguments.
            Returns None if no parameters are defined.
        """
        params = self.parameters or {}
        name = self.name

        if not params.get("properties"):
            return None

        fields = {}
        for p_name, p_meta in params["properties"].items():
            # Infer Python type from JSON schema
            p_type = str
            match p_meta.get("type"):
                case "number":
                    p_type = float
                case "integer":
                    p_type = int
                case "boolean":
                    p_type = bool
                case "array":
                    p_type = list
                case "object":
                    p_type = dict

            fields[p_name] = (
                p_type,
                Field(
                    ...,
                    description=p_meta.get("description", ""),
                ),
            )

        ArgsSchema = create_model(f"{name}_Args", **fields)

        return ArgsSchema

    class Config:
        # Permite serializar incluso si se agregan tipos dinámicos
        arbitrary_types_allowed = True
        json_encoders = {type: lambda v: str(v)}


class MCPServerStatus(BaseModel):
    """Status of an MCP server connection"""

    name: str
    url: str
    connected: bool
    last_ping: Optional[str] = None
    tools_count: int = 0
    error_message: Optional[str] = None


class MCPServiceConfig(BaseModel):
    """Configuration for MCP service"""

    config_path: str = Field(
        "core/config/mcp_servers.json", description="Path to MCP configuration file"
    )
    enable_auto_discovery: bool = Field(
        True, description="Enable automatic tool discovery"
    )
    default_timeout: int = Field(30, description="Default timeout for tool calls")
    max_retries: int = Field(3, description="Maximum retry attempts")
