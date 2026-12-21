"""Демонстрационный скрипт: отправляет демо-заявки в запущенный сервис.

Перед запуском должен быть запущен сервер:
    uvicorn app.main:app --reload

Запуск:  python demo.py
"""
import json
import sys
from pathlib import Path

import httpx

BASE_URL = "http://127.0.0.1:8000"
DEMO_FILE = Path(__file__).resolve().parent / "data" / "demo_tickets.json"


def main() -> None:
    if not DEMO_FILE.exists():
        print(f"Нет файла с демо-данными: {DEMO_FILE}")
        sys.exit(1)

    tickets = json.loads(DEMO_FILE.read_text(encoding="utf-8-sig"))["tickets"]
    print(f"Сервис: {BASE_URL}, заявок в демо-наборе: {len(tickets)}")

    with httpx.Client(base_url=BASE_URL, timeout=180.0) as client:
        health = client.get("/api/health").json()
        print(f"Состояние сервиса: {health['status']}, LLM: {health['llm_provider']}")

        for ticket in tickets:
            print("\n" + "=" * 70)
            print(f"Заявка #{ticket['id']}: {ticket['description']}")
            print(f"Текст: {ticket['text'][:160]}...")
            resp = client.post("/api/tickets/classify",
                               json={"text": ticket["text"], "source": "demo"})
            if resp.status_code != 200:
                print(f"  Ошибка: {resp.status_code} {resp.text}")
                continue
            result = resp.json()
            print(f"  Категория:      {result.get('category') or 'не определена'}"
                  + (f" / {result['subcategory']}" if result.get("subcategory") else ""))
            print(f"  Срочность:      {result['urgency']}")
            print(f"  Кратко:         {result['summary']}")
            print(f"  Ключевые слова: {', '.join(result['keywords'])}")
            print(f"  Маршрутизация:  {result['routing']['department']}")
            print(f"  Вопрос(ы):      "
                  + ("; ".join(result["questions"]) if result["questions"] else "не требуются"))
            print(f"  Ручная обработка: {'да' if result['needs_manual_review'] else 'нет'}")
            print(f"  JSON целиком:   {json.dumps(result, ensure_ascii=False)[:400]}...")


if __name__ == "__main__":
    main()
