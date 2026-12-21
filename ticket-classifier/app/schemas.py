"""Pydantic-схемы: входные данные и структурированный результат классификации."""
from pydantic import BaseModel, Field


class TicketIn(BaseModel):
    """Заявка, принимаемая сервисом."""

    text: str = Field(min_length=1, max_length=20000)
    source: str = "api"  # источник: api, web, service-desk и т.п.


class RoutingOut(BaseModel):
    """Рекомендация по маршрутизации."""

    department: str
    matched_rule: str | None = None
    reason: str


class TicketOut(BaseModel):
    """Структурированный результат обработки заявки."""

    ticket_id: int
    source: str
    llm_used: bool
    category: str | None = None
    subcategory: str | None = None
    category_source: str  # "llm" | "heuristic" | "none"
    needs_manual_review: bool
    summary: str
    keywords: list[str]
    urgency: str  # "low" | "normal" | "high"
    info_sufficient: bool
    questions: list[str]  # уточняющие вопросы при нехватке данных
    extra_fields: dict  # доп. структурированные поля (адрес, объект и т.п.)
    routing: RoutingOut


class CategoryIn(BaseModel):
    """Категория справочника (для настройки через API)."""

    name: str = Field(min_length=1, max_length=100)
    parent_id: int | None = None
    description: str = ""
    keywords: str = ""
    department: str = ""


class RuleIn(BaseModel):
    """Правило маршрутизации (для настройки через API)."""

    department: str = Field(min_length=1, max_length=150)
    keywords: str = ""
    category_name: str = ""
    priority: int = 100
