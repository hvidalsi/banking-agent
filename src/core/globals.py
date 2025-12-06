from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from services.mcp_manager import MCPManager
    from services.memory_manager import MemoryManager

mcp_manager: Optional["MCPManager"] = None
memory_manager: Optional["MemoryManager"] = None

def set_mcp_manager(manager: "MCPManager") -> None:
    """
    Set the global MCP manager instance

    Args:
        Manager: MCP Manager instance
    """
    global mcp_manager
    mcp_manager = manager

def get_mcp_manager() -> Optional["MCPManager"]:
    """
    Get the global MCP manager instance

    Returns:
        MCPManager: A MCP Manager instance or None if not set
    
    """
    return mcp_manager


def set_memory_manager(manager: "MemoryManager") -> None:
    """
    Set the global Memory manager instance

    Args:
        Manager: Memory Manager instance
    """
    global memory_manager
    memory_manager = manager


def get_memory_manager() -> Optional["MemoryManager"]:
    """
    Get the global Memory manager instance

    Returns:
        MemoryManager: A Memory Manager instance or None if not set
    
    """
    return memory_manager