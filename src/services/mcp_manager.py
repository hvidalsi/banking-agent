import json
import os
from pathlib import Path
from typing import Dict, List, Optional

from fastmcp import Client
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from core.config import settings
from core.logger import setup_logger
from models.mcp_models import (
    MCPConfiguration,
    MCPServerStatus,
    MCPServiceConfig,
    MCPTool,
)

logger = setup_logger(__name__)


class MCPManager:
    """Manager for MCP server connections and tool discovery using FastMCP client"""

    def __init__(self, config: Optional[MCPServiceConfig] = None):
        if config:
            self.service_config = config
        else:
            self.service_config = MCPServiceConfig()
        self.langchain_client: MultiServerMCPClient = None

        self.config: Optional[MCPConfiguration] = None
        self.config_data = None
        self.servers: Dict[str, MCPServerStatus] = {}
        self.tools: Dict[str, MCPTool] = {}
        self.client: Optional[Client] = None
        self._initialized = False

    async def _load_configuration(self) -> None:
        """Load MCP configuration from JSON file"""
        try:
            # print(settings.root_path)
            config_file = Path(
                os.path.join(settings.root_path, self.service_config.config_path)
            )
            if not config_file.exists():
                logger.warning(
                    f"MCP config file not found: {self.service_config.config_path}"
                )
                self.config = MCPConfiguration(mcpServers={})
                return

            with open(config_file, "r", encoding="utf-8") as f:
                config_data = json.load(f)

            self.config = MCPConfiguration(**config_data)
            logger.info(
                f"Loaded MCP configuration with {len(self.config.mcpServers)} servers"
            )
            self.config_data = config_data["mcpServers"]
            # self.langchain_client = MultiServerMCPClient(config_data)

        except Exception as e:
            logger.error(f"Error loading MCP configuration: {e}")
            raise

    async def _discover_langchain_tools(self) -> None:
        logger.info("Descubriendo herramientas de todos los servidores MCP...")
        self.tools: List[BaseTool] = await self.langchain_client.get_tools()

    async def _connect_servers(self) -> None:
        if not self.config_data:
            return
        self.langchain_client = MultiServerMCPClient(self.config_data)
        await self._discover_langchain_tools()
        logger.info(f"{len(self.tools)} herramientas disponibles")

    def get_avail_langchain_tools(self) -> List[BaseTool]:
        return self.tools

    async def initialize(self) -> bool:
        try:
            await self._load_configuration()
            await self._connect_servers()
            logger.info(
                f"MCP Manager initialized with {len(self.config.mcpServers)} servers"
            )
            return True
        except Exception as e:
            logger.error(f"Failed to initialize MCP Manager: {e}")

            return False

    def get_server_status(self) -> List[MCPServerStatus]:
        """
        Get status of all MCP servers

        Returns:
            List of MCPServerStatus
        """
        return list(self.servers.values())

    def is_initialized(self) -> bool:
        """
        Check if MCP manager is initialized

        Returns:
            True if initialized, else False
        """
        return self._initialized

    async def close(self) -> None:
        """Close all MCP connections"""
        if self.client:
            try:
                pass
            except Exception as e:
                logger.warning(f"Error closing MCP client: {e}")

        self.client = None
        self.servers.clear()
        self.tools.clear()
        self._initialized = False

        logger.info("MCP Manager closed")
