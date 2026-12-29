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

    database_url:SecretStr

    # Pinecone
    pinecone_api_key: SecretStr
    pinecone_index_name: str
    pinecone_namespace: str = ""
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"

    # Langfuse
    langfuse_public_key: str
    langfuse_secret_key: SecretStr
    langfuse_base_url: str = "https://us.cloud.langfuse.com"

    # embedding model
    google_api_key: SecretStr 
    embedding_model: str = "gemini-embedding-2"

    #nemo
    enable_nemo:bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
