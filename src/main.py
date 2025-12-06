from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import routes
from core.config import settings
from core.globals import set_mcp_manager, set_memory_manager
from core.logger import setup_logger
from services.mcp_manager import MCPManager
from services.memory_manager import MemoryManager

logger = setup_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global global_mcp_manager
    global global_memory_manager
    logger.info(f"Iniciando {settings.server_name} {settings.server_version}")
    logger.info(f"Modo de depuración: {settings.environment}")
    if settings.enable_memory:
        global_memory_manager = MemoryManager()
        set_memory_manager(global_memory_manager)
    if settings.enable_mcp:
        logger.info("Inicializando MCP Manager...")
        global_mcp_manager = MCPManager()
        try:
            result = await global_mcp_manager.initialize()
            if result:
                logger.info("MCP Manager initialized successfully")
                set_mcp_manager(global_mcp_manager)
            else:
                logger.warning("MCP Manager initialization returned False")
                logger.info("System will continue without MCP tools")
        except Exception as e:
            logger.warning(f"MCP initialization failed: {e}")
            logger.info("System will continue without MCP tools")
    else:
        logger.info("MCP Manager disabled (ENABLE_MCP=false)")
    yield

    logger.info(f"Cerrando {settings.server_name}")
    if global_mcp_manager:
        try:
            await global_mcp_manager.close()
            logger.info("MCP Manager closed")
        except Exception as e:
            logger.warning(f" Error closing MCP Manager: {e}")


app = FastAPI(
    title=settings.server_name,
    description="API Agente Bancario",
    version=settings.server_version,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes.health)
app.include_router(routes.agent)


@app.get("/")
def root():
    """
    Endpoint raíz
    """
    return {
        "message": f"Bienvenido a {settings.server_name}",
        "docs": "/docs",
        "version": "settings.server_version",
    }
