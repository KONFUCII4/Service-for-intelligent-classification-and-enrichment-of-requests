"""Основной конвейер классификации заявки.

Этапы: получение текста -> извлечение полей (LLM или эвристика) ->
проверка категорий по справочнику -> правила маршрутизации -> структурированный JSON.

LLM отвечает за семантическое извлечение, Backend — за детерминированную
проверку по справочнику и правила назначения (архитектурное требование задания).
"""
import json
import re

from sqlalchemy.orm import Session

from .config import settings
from .llm import UNDETERMINED, LLMError, llm_classify
from .models import Category, TicketRecord
from .routing import apply_routing

# Остановочные слова для эвристического выделения ключевых слов.
_STOPWORDS = {
    "и", "в", "во", "не", "что", "он", "на", "на", "с", "со", "как", "а", "то",
    "все", "она", "так", "его", "но", "да", "ты", "к", "у", "же", "вы", "за",
    "бы", "по", "т", "об", "при", "без", "под", "стало", "прошу", "помогите",
    "пожалуйста", "здравствуйте", "добрый", "день", "вечер", "реально",
    "просто", "какой-то", "какая-то", "что-то", "чтобы", "ещё", "уже",
    "very", "the", "and",
}

_EMERGENCY_MARKERS = (
    "авария", "прорыв", "затопл", "разлив", "отключени", "света нет",
    "без света", "течёт", "течет", "горит", "загорел", "дым", "угроз",
    "скорая", "скор",
)


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _emergency(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _EMERGENCY_MARKERS)


def heuristic_classify(session, text: str) -> dict:
    """Детерминированный классификатор по ключевым словам справочника.

    Используется как резервный режим (LLM недоступен или LLM_PROVIDER=none),
    чтобы прототип можно было проверить без локальной модели.
    """
    lowered = text.lower()
    # Вес ключевого слова — его длина: длинное специфичное слово
    # («водоснабжение», «квартира») — более сильный сигнал, чем «вода».
    candidates: list[tuple[int, int, object]] = []  # (счёт, глубина, категория)
    for cat in session.query(Category).all():
        words = [w.strip().lower() for w in cat.keywords.split(",") if w.strip()]
        score = sum(len(w) for w in words if w in lowered)
        if score:
            depth = 1 if cat.parent_id else 0
            candidates.append((score, depth, cat))

    # Побеждает категория с наибольшим счётом; при равенстве — более
    # конкретная ( подрубрика ), т.к. её ключевые слова совпали точнее.
    best_cat = min(candidates, key=lambda c: (-c[0], -c[1], c[2].name)) if candidates else None
    # Неоднозначность: другая категория той же глубины в 1 балл от лидера.
    ambiguous = False
    if best_cat:
        rivals = [c[0] for c in candidates if c[1] == best_cat[1] and c[2] is not best_cat[2]]
        ambiguous = bool(rivals) and best_cat[0] - max(rivals) <= 1

    # Краткое содержание: первое предложение (до 200 символов).
    first = _normalize(re.split(r"(?<=[.!?])\s+", text)[0])
    summary = first[:200]

    # Ключевые слова: длинные слова без стоп-слов, по частоте.
    words = re.findall(r"[а-яА-ЯёЁa-zA-Z-]{4,}", text.lower())
    freq: dict[str, int] = {}
    for word in words:
        if word not in _STOPWORDS:
            freq[word] = freq.get(word, 0) + 1
    keywords = [w for w, _ in sorted(freq.items(), key=lambda x: (-x[1], x[0]))[:6]]

    # достаточность информации: длина текста и наличие конкретных деталей
    info_sufficient = len(text) >= 60 and not ambiguous
    questions = [] if info_sufficient else [
        "Уточните, пожалуйста, что именно случилось и по какому адресу это происходит?",
        "Когда возникла проблема и затрагивает ли она других жителей?",
    ]

    # Если победила подрубрика — поднимаемся к родительской категории,
    # чтобы ответ был в формате «категория → подрубрика».
    category, subcategory = None, None
    if best_cat and not ambiguous:
        winner = best_cat[2]
        if winner.parent_id is not None:
            parent = session.get(Category, winner.parent_id)
            if parent is not None:
                category, subcategory = parent.name, winner.name
        if category is None:
            category = winner.name
    elif not candidates:
        category = UNDETERMINED

    return {
        "category": category,
        "subcategory": subcategory,
        "summary": summary or "Краткое содержание недоступно",
        "keywords": keywords,
        "urgency": "high" if _emergency(text) else ("normal" if info_sufficient else "low"),
        "info_sufficient": info_sufficient,
        "questions": questions,
        "extra_fields": {},
    }


def _find_category(session, name: str | None):
    """Ищет категорию или подрубрику по названию (без учёта регистра)."""
    if not name or name.strip().lower() == UNDETERMINED.lower():
        return None
    return session.query(Category).filter(Category.name.ilike(name.strip())).first()


def classify(session: Session, text: str, source: str = "api") -> dict:
    """Полный цикл обработки заявки. Возвращает структурированный результат."""
    text = _normalize(text)
    if not text:
        raise ValueError("Текст заявки пуст")

    # 1. Извлечение полей: LLM, при сбое — эвристика.
    llm_used = False
    llm_error = None
    try:
        raw = llm_classify(session, text)
        llm_used = True
    except (LLMError, ValueError) as exc:
        llm_error = str(exc)
        raw = heuristic_classify(session, text)

    # 2. Проверка категорий по справочнику.
    category = _find_category(session, raw.get("category"))
    subcategory = _find_category(session, raw.get("subcategory"))

    needs_manual_review = False
    category_name = None
    subcategory_name = None
    if category is None:
        # Модель не нашла подходящую категорию или вернула вне справочника.
        suggested = raw.get("category")
        if suggested and suggested.strip().lower() != UNDETERMINED.lower():
            needs_manual_review = True  # заявка вне справочника — на ручную обработку
        category_name = None
        subcategory_name = None
    else:
        category_name = category.name
        # Подрубрика должна быть дочерней по отношению к категории.
        if subcategory and subcategory.parent_id == category.id:
            subcategory_name = subcategory.name
        elif subcategory:
            # LLM указала подрубрику не из этой категории — сбрасываем, флаг ручному контролю.
            subcategory_name = None
            needs_manual_review = True

    # 3. Маршрутизация обычным кодом по правилам из БД.
    routing = apply_routing(session, text, category_name or subcategory_name)
    if category_name is None:
        # Неоднозначная заявка без категории — диспетчеру.
        routing = {
            "department": routing["department"]
            if routing["matched_rule"]
            else "Отдел работы с обращениями (диспетчерская)",
            "matched_rule": routing["matched_rule"],
            "reason": routing["reason"],
        }
        needs_manual_review = True

    # 4. Нормализация полей ответа.
    questions = [str(q) for q in (raw.get("questions") or []) if str(q).strip()]
    info_sufficient = bool(raw.get("info_sufficient", True)) and bool(category_name)
    if not info_sufficient and not questions:
        questions = [
            "Уточните, пожалуйста, подробности: что случилось, где и когда?",
        ]
    urgency = str(raw.get("urgency") or "normal").lower()
    if urgency not in ("low", "normal", "high"):
        urgency = "normal"

    extra_fields = {
        str(k): str(v)
        for k, v in (raw.get("extra_fields") or {}).items()
        if str(v).strip()
    }

    result = {
        "ticket_id": 0,  # будет заменён на id записи в БД
        "source": source,
        "llm_used": llm_used,
        "llm_error": llm_error,
        "category": category_name,
        "subcategory": subcategory_name,
        "category_source": "llm" if llm_used else "heuristic",
        "needs_manual_review": needs_manual_review,
        "summary": _normalize(str(raw.get("summary") or ""))[:500],
        "keywords": [str(k).strip().lower() for k in (raw.get("keywords") or []) if str(k).strip()],
        "urgency": urgency,
        "info_sufficient": info_sufficient,
        "questions": questions,
        "extra_fields": extra_fields,
        "routing": routing,
    }

    # 5. Сохраняем в журнал заявок.
    record = TicketRecord(
        source=source,
        text=text,
        result_json=json.dumps(result, ensure_ascii=False),
        llm_used=1 if llm_used else 0,
    )
    session.add(record)
    session.commit()
    result["ticket_id"] = record.id
    return result
