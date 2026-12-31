from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Values come from environment variables or the .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",  # relative to the folder you run the app from
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    #postgresql
    database_url:str = ''

    # Pinecone
    pinecone_api_key: str = ''
    pinecone_index_name: str = "multi-agent-support"
    pinecone_namespace: str = ""
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"

    # Langfuse
    langfuse_public_key: str
    langfuse_secret_key: SecretStr
    langfuse_base_url: str = "https://us.cloud.langfuse.com"

    # embedding model
    groq_api_key: str = ''
    embedding_model: str = "gemini-embedding-2"
    google_api_key:str = ''
    
    # chat model
    chat_model: str = "openai/gpt-oss-120b"

    #nemo
    enable_nemo:bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
