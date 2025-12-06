# Banking Agent Microservice

Este microservicio implementa un Agente Bancario inteligente utilizando FastAPI, LangChain y el Protocolo de Contexto de Modelo (MCP). Está diseñado para interactuar con usuarios, gestionar herramientas bancarias y mantener el contexto de la conversación.

## 📋 Características Principales

*   **API RESTful con FastAPI**: Endpoints robustos y documentados para la interacción con el agente.
*   **Agente LangChain**: Utiliza `LangGraph` para orquestar flujos de conversación complejos y manejo de estado.
*   **Soporte MCP (Model Context Protocol)**: Integración dinámica de herramientas a través de `MCPManager`.
*   **Gestión de Memoria**: Persistencia de conversaciones y estado del agente mediante `MemoryManager`.
*   **Human-in-the-loop**: Capacidad para solicitar aprobación humana en operaciones sensibles (ej. transferencias).
*   **Streaming en Tiempo Real**: Respuestas y eventos del agente transmitidos en tiempo real.
*   **Configuración Flexible**: Gestión de entornos y configuraciones mediante `pydantic-settings`.

## 📂 Estructura del Proyecto

```text
src/
├── api/                # Definición de rutas y endpoints de la API
│   └── routes/         # Routers específicos (agent, health, etc.)
├── core/               # Componentes centrales del sistema
│   ├── config/         # Configuración y variables de entorno
│   ├── globals.py      # Variables globales y singletons
│   └── logger.py       # Configuración de logging
├── models/             # Modelos de datos Pydantic
│   ├── agent_models.py # Modelos para el servicio del agente
│   ├── api.py          # Modelos de solicitud/respuesta API
│   └── mcp_models.py   # Modelos para herramientas MCP
├── services/           # Lógica de negocio y servicios
│   ├── agent_service.py      # Lógica principal del agente LangChain
│   ├── mcp_manager.py        # Gestión de herramientas MCP
│   ├── memory_manager.py     # Gestión de memoria y checkpointing
│   └── middleware_service.py # Middlewares para el agente
├── utils/              # Utilidades y helpers
└── main.py             # Punto de entrada de la aplicación
```

## 🚀 Arquitectura del Sistema

El siguiente diagrama muestra la interacción entre los componentes principales del microservicio:

```mermaid
graph TD
    User["Usuario / Cliente"] <--> API["FastAPI (main.py)"]
    
    subgraph "Banking Agent Service"
        API <--> AgentService[Agent Service]
        AgentService <--> LangGraph[LangGraph Agent]
        
        LangGraph <--> LLM[OpenAI LLM]
        LangGraph <--> Memory[Memory Manager]
        LangGraph <--> MCP[MCP Manager]
        
        MCP <--> Tools[Herramientas Bancarias]
    end
    
    Memory -.-> DB[(Persistencia)]
```

## 🔄 Flujo de Ejecución del Agente

Diagrama de secuencia simplificado del procesamiento de una solicitud de usuario:

```mermaid
sequenceDiagram
    participant User as Usuario
    participant API as API Endpoint
    participant Agent as Agent Service
    participant LLM as "Modelo (LLM)"
    participant Tools as Herramientas

    User->>API: POST /agent/chat (Mensaje)
    API->>Agent: process_stream(input)
    
    loop Ciclo de Razonamiento
        Agent->>LLM: Invocar con historial + herramientas
        LLM-->>Agent: Decisión (Texto o Tool Call)
        
        alt es Tool Call
            Agent->>Tools: Ejecutar Herramienta
            Tools-->>Agent: Resultado
            Agent->>LLM: Enviar Resultado
        else es Texto Final
            Agent-->>API: Stream Respuesta
            API-->>User: Stream Respuesta
        else es Interrupción (Human-in-the-loop)
            Agent-->>API: Solicitar Aprobación
            API-->>User: Evento de Interrupción
        end
    end
```

## ⚙️ Configuración (Variables de Entorno)

El servicio se configura mediante un archivo `.env`. Las principales variables son:

| Variable | Descripción | Ejemplo |
|----------|-------------|---------|
| `SERVER_NAME` | Nombre del servicio | `BankingAgent` |
| `ENVIRONMENT` | Entorno de ejecución | `dev`, `prod` |
| `PORT` | Puerto del servidor | `8000` |
| `LOG_LEVEL` | Nivel de log | `INFO`, `DEBUG` |
| `OPENAI_API_KEY` | API Key de OpenAI | `sk-...` |
| `DEFAULT_MODEL` | Modelo LLM por defecto | `gpt-4o` |
| `ENABLE_MCP` | Habilitar herramientas MCP | `true` |
| `ENABLE_MEMORY` | Habilitar persistencia | `true` |

## 🛠️ Instalación y Ejecución

1.  **Instalar dependencias**:
    ```bash
    pip install -r requirements.txt
    ```

2.  **Configurar entorno**:
    Crear un archivo `.env` basado en la tabla de configuración.

3.  **Ejecutar servidor**:
    ```bash
    uvicorn src.main:app --reload
    ```

4.  **Documentación API**:
    Acceder a `http://localhost:8000/docs` para ver la documentación interactiva de Swagger UI.
