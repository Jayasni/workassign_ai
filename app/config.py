
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://workassign:workassign@localhost:5432/workassign"
    jwt_secret: str = "development-only-change-me"
    jwt_expire_minutes: int = 60
    admin_email: str = "admin@workassign.local"
    admin_password: str = "ChangeMe123!"
    upload_dir: str = "./uploads"
    chroma_dir: str = "./chroma"
    max_upload_mb: int = 50
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    frontend_origin: str = "http://localhost:5173"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
