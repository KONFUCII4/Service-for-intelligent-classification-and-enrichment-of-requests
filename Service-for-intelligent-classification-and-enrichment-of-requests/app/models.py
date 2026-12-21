"""Модели БД: справочник категорий, правила маршрутизации, журнал заявок."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Category(Base):
    """Категория (и подрубрика) справочника классификации."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id"), nullable=True
    )
    description: Mapped[str] = mapped_column(Text, default="")
    # Ключевые слова через запятую — используются эвристическим режимом
    # и подсказками для LLM.
    keywords: Mapped[str] = mapped_column(Text, default="")
    # Подразделение по умолчанию для этой категории (правило маршрутизации).
    department: Mapped[str] = mapped_column(String(150), default="")

    parent: Mapped["Category | None"] = relationship(remote_side=[id])
    children: Mapped[list["Category"]] = relationship(overlaps="parent")


class RoutingRule(Base):
    """Правило назначения подразделения.

    Если задан category_name — правило срабатывает для указанной категории.
    Иначе срабатывает, если в тексте заявки есть хотя бы одно из keywords.
    Правила применяются обычным кодом по убыванию priority (меньше — выше).
    """

    __tablename__ = "routing_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department: Mapped[str] = mapped_column(String(150))
    keywords: Mapped[str] = mapped_column(Text, default="")
    category_name: Mapped[str] = mapped_column(String(100), default="")
    priority: Mapped[int] = mapped_column(Integer, default=100)


class TicketRecord(Base):
    """Журнал обработанных заявок (история классификаций)."""

    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
    source: Mapped[str] = mapped_column(String(50), default="api")
    text: Mapped[str] = mapped_column(Text)
    result_json: Mapped[str] = mapped_column(Text)
    llm_used: Mapped[int] = mapped_column(Integer, default=0)
