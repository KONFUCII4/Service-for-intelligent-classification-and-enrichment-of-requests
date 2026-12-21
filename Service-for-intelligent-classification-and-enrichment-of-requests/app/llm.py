"""Взаимодействие с LLM.

Поддерживаются два варианта:
- "ollama"  — локальный сервер Ollama (эндпоинт /api/chat, режим format="json");
- "openai"  — любой OpenAI-совместимый сервер (LM Studio и др., /v1/chat/completions).

Модель возвращает строго структурированный JSON; Backend дополнительно
проверяет категории по справочнику (см. classifier.py).
"""
import json
import re

import httpx

from .config import settings

# Отметка "не определено", которую может вернуть модель.
UNDETERMINED = "Не определена"


class LLMError(Exception):
    """Ошибка доступа к модели или некорректный ответ."""


def _extract_json(text: str) -> dict:
    """Достаёт JSON-объект из ответа модели (в т.ч. с обёрткой из текста)."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                raise LLMError("Модель вернула ответ, не являющийся JSON")
        raise LLMError("Модель вернула ответ, не являющийся JSON")


def build_prompt(text: str, categories_block: str) -> str:
    return (
        "Ты — классификатор заявок в службу поддержки (Service Desk) "
        "муниципального образования.\n\n"
        f"СПРАВОЧНИК КАТЕГОРИЙ (используй только его, имена пиши точно):\n"
        f"{categories_block}\n\n"
        f"ТЕКСТ ЗАЯВКИ ОТ ГРАЖДАНИНА:\n<<<\n{text}\n>>>\n\n"
        "Проанализируй заявку и верни РОВНО один JSON-объект без пояснений "
        "со следующими полями:\n"
        '- "category": категория из справочника (родительская) или null, '
        f'если подходит только "{UNDETERMINED}" или категорий нет;\n'
        '- "subcategory": подрубрика из справочника или null;\n'
        '- "summary": краткое содержание заявки (1–2 предложения);\n'
        '- "keywords": 3–6 ключевых слов строкой в нижнем регистре;\n'
        '- "urgency": "low", "normal" или "high" (аварии, угроза — "high");\n'
        '- "info_sufficient": true, если данных достаточно для обработки, '
        'иначе false;\n'
        '- "questions": массив уточняющих вопросов гражданину, если данных '
        'не хватает (иначе пустой массив);\n'
        '- "extra_fields": объект с найденными полями: "address", "object", '
        '"contact" (пустые поля пропускай).\n\n'
        "Если заявка неоднозначна или не относится ни к одной категории, "
        f'укажи category = "{UNDETERMINED}" и info_sufficient = false.'
    )


def _categories_for_prompt(session) -> str:
    from .models import Category

    lines = []
    for cat in session.query(Category).order_by(Category.id).all():
        entry = f"- {cat.name}"
        if cat.description:
            entry += f" — {cat.description}"
        if cat.keywords:
            entry += f" (ключевые слова: {cat.keywords})"
        if cat.parent_id:
            parent = session.get(Category, cat.parent_id)
            entry += f" [подрубрика категории «{parent.name}»]"
        lines.append(entry)
    return "\n".join(lines)


def llm_classify(session, text: str) -> dict:
    """Возвращает структурированный ответ LLM. Бросает LLMError при сбое."""
    if settings.llm_provider == "none":
        raise LLMError("LLM отключён в настройках (LLM_PROVIDER=none)")

    prompt = build_prompt(text, _categories_for_prompt(session))
    base = settings.llm_base_url.rstrip("/")

    try:
        if settings.llm_provider == "ollama":
            url = f"{base}/api/chat"
            payload = {
                "model": settings.llm_model,
                "messages": [
                    {"role": "system", "content": "Отвечай только корректным JSON."},
                    {"role": "user", "content": prompt},
                ],
                "format": "json",
                "stream": False,
                "options": {"temperature": 0},
            }
        elif settings.llm_provider == "openai":
            url = f"{base}/v1/chat/completions"
            payload = {
                "model": settings.llm_model,
                "messages": [
                    {"role": "system", "content": "Отвечай только корректным JSON."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0,
                "stream": False,
                "response_format": {"type": "json_object"},
            }
        else:
            raise LLMError(
                f"Неизвестный LLM_PROVIDER: {settings.llm_provider} "
                "(допустимо: ollama, openai, none)"
            )

        with httpx.Client(timeout=settings.llm_timeout_sec) as client:
            response = client.post(url, json=payload)
            response.raise_for_status()
        data = response.json()

        if settings.llm_provider == "ollama":
            content = data["message"]["content"]
        else:
            content = data["choices"][0]["message"]["content"]

        return _extract_json(content)
    except httpx.HTTPError as exc:
        raise LLMError(f"Сервер моделей недоступен или вернул ошибку: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise LLMError(f"Сервер моделей вернул не-JSON ответ: {exc}") from exc
    except (KeyError, IndexError) as exc:
        raise LLMError(f"Неожиданный формат ответа модели: {exc}") from exc
