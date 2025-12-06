from pathlib import PurePath

from pydantic import Field
from pydantic_settings import BaseSettings

# from typing import Optional


class Settings(BaseSettings):
    # Server
    server_name: str = Field(...)
    server_version: str = Field(...)
    port: int = Field(...)
    environment: str = Field(...)

    # Logging
    log_level: str = Field(...)
    log_to_file: bool = Field(...)

    enable_mcp: bool = Field(...)
    enable_memory: bool = Field(...)

    openai_api_key: str = Field(...)
    default_model: str = Field(...)
    default_temperature: str = Field(...)

    api_prefix: str = Field(...)

    root_path: str = str(PurePath(__file__).parents[2])

    class Config:
        env_file = ".env"
        case_sensitive = False
        env_file_encoding = "utf-8"
