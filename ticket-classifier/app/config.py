"""Настройки сервиса.

Значения читаются из переменных окружения и файла .env (см. .env.example).
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Провайдер LLM:
    #   "ollama" — локальный Ollama (эндпоинт /api/chat, формат JSON);
    #   "openai" — любой OpenAI-совместимый сервер (LM Studio и др., /v1/chat/completions);
    #   "none"   — не использовать LLM, только эвристический классификатор (демо без ИИ).
    llm_provider: str = "ollama"

    # Базовый адрес сервера моделей (без завершающего слэша).
    llm_base_url: str = "http://127.0.0.1:11434"

    # Имя модели. В Ollama — тег (например "qwen3:8b").
    llm_model: str = "qwen3:8b"

    # Таймаут запроса к модели, секунд.
    llm_timeout_sec: float = 120.0

    # Строка подключения к БД (по умолчанию SQLite в ./data).
    database_url: str = "sqlite:///./data/tickets.db"


settings = Settings()
