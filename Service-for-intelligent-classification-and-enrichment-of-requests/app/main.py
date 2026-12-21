"""Backend-сервис интеллектуальной классификации и обогащения заявок.

Задание 5.11 (практика по муниципальным ИС). REST API принимает произвольный
текст заявки, классифицирует его по настраиваемому справочнику категорий,
формирует краткое содержание, ключевые слова, рекомендацию по маршрутизации,
определяет достаточность информации и возвращает структурированный JSON.

Запуск:  uvicorn app.main:app --reload
"""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .classifier import classify
from .config import settings
from .database import Base, SessionLocal, engine, get_session
from .models import Category, RoutingRule, TicketRecord
from .schemas import CategoryIn, RuleIn, TicketIn, TicketOut
from .seed import seed

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        seed(session)
    finally:
        session.close()
    yield


app = FastAPI(
    title="Сервис классификации и обогащения заявок",
    description=(
        "Прототип API-сервиса для Service Desk: классификация заявок по "
        "настраиваемому справочнику, краткое содержание, ключевые слова, "
        "маршрутизация, уточняющие вопросы (задание 5.11)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model,
    }


@app.post("/api/tickets/classify", response_model=TicketOut)
def classify_ticket(payload: TicketIn, session: Session = Depends(get_session)):
    """Основной эндпоинт: классификация и обогащение заявки."""
    try:
        result = classify(session, payload.text, payload.source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return TicketOut(**{k: v for k, v in result.items() if k != "llm_error"})


@app.get("/api/tickets")
def ticket_history(limit: int = 50, session: Session = Depends(get_session)):
    """История обработанных заявок (журнал)."""
    records = (
        session.query(TicketRecord)
        .order_by(TicketRecord.id.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
    items = []
    for r in records:
        try:
            result = json.loads(r.result_json)
        except json.JSONDecodeError:
            result = {}  # повреждённая запись — отдаём пустой результат
        items.append({
            "ticket_id": r.id,
            "created_at": r.created_at.isoformat().replace("+00:00", "Z"),
            "source": r.source,
            "llm_used": bool(r.llm_used),
            "text": r.text[:300],
            "result": result,
        })
    return items


# --- Настройка справочника категорий ---

@app.get("/api/categories")
def list_categories(session: Session = Depends(get_session)):
    return [
        {
            "id": c.id,
            "name": c.name,
            "parent_id": c.parent_id,
            "description": c.description,
            "keywords": c.keywords,
            "department": c.department,
        }
        for c in session.query(Category).order_by(Category.id).all()
    ]


@app.post("/api/categories", status_code=201)
def create_category(payload: CategoryIn, session: Session = Depends(get_session)):
    if session.query(Category).filter(Category.name == payload.name).first():
        raise HTTPException(status_code=409, detail="Категория с таким именем уже существует")
    if payload.parent_id and not session.get(Category, payload.parent_id):
        raise HTTPException(status_code=400, detail="Родительская категория не найдена")
    cat = Category(
        name=payload.name, parent_id=payload.parent_id,
        description=payload.description, keywords=payload.keywords,
        department=payload.department,
    )
    session.add(cat)
    session.commit()
    return {"id": cat.id, "name": cat.name}


# --- Настройка правил маршрутизации ---

@app.get("/api/rules")
def list_rules(session: Session = Depends(get_session)):
    return [
        {
            "id": r.id,
            "department": r.department,
            "keywords": r.keywords,
            "category_name": r.category_name,
            "priority": r.priority,
        }
        for r in session.query(RoutingRule).order_by(RoutingRule.priority).all()
    ]


@app.post("/api/rules", status_code=201)
def create_rule(payload: RuleIn, session: Session = Depends(get_session)):
    rule = RoutingRule(
        department=payload.department, keywords=payload.keywords,
        category_name=payload.category_name, priority=payload.priority,
    )
    session.add(rule)
    session.commit()
    return {"id": rule.id, "department": rule.department}


# --- Простой интерфейс проверки результата (доп. функционал) ---

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")
