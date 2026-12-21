"""Подключение к базе данных (SQLAlchemy, SQLite по умолчанию)."""
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def _ensure_dir(url: str) -> None:
    # Для SQLite создаём каталог БД, если его нет.
    if url.startswith("sqlite"):
        path = url.split("sqlite:///")[-1]
        db_dir = Path(path).parent
        if str(db_dir) not in ("", "."):
            os.makedirs(db_dir, exist_ok=True)


_ensure_dir(settings.database_url)

engine = create_engine(settings.database_url, echo=False)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session():
    """Зависимость FastAPI: сессия БД с автозакрытием."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
