"""Быстрая проверка кодов ответов API (временный тест).

Тестовые записи не оставляют в БД: дубликат ищем по существующей
категории, а созданное правило удаляем напрямую через сессию.
"""
import httpx
from app.database import SessionLocal
from app.models import RoutingRule

BASE = "http://127.0.0.1:8000"
c = httpx.Client(base_url=BASE, timeout=15)
fails = []

def check(name, got, want):
    ok = got == want
    print(f"{'OK ' if ok else 'FAIL'} {name}: {got} (ожидалось {want})")
    if not ok:
        fails.append(name)

# 1. classify: пустой текст -> 422 (валидация Pydantic)
check("classify пустой текст",
      c.post("/api/tickets/classify", json={"text": ""}).status_code, 422)

# 2. classify: текст > 20000 -> 422 (валидация Pydantic)
check("classify слишком длинный",
      c.post("/api/tickets/classify", json={"text": "а" * 20001}).status_code, 422)

# 2b. classify: невалидный JSON -> 422
check("classify невалидный JSON",
      c.post("/api/tickets/classify", content="{не json".encode("utf-8"),
             headers={"Content-Type": "application/json"}).status_code, 422)

# 3. classify: нормальная заявка -> 200 и корректная классификация
r = c.post("/api/tickets/classify", json={"text": "Прорыв трубы, вода затопила квартиру", "source": "smoke"})
check("classify нормальная заявка", r.status_code, 200)
body = r.json()
check("классификация аварийной", body.get("category"), "Жилищно-коммунальное хозяйство")
check("подрубрика", body.get("subcategory"), "Водоснабжение")
check("срочность high", body.get("urgency"), "high")
check("маршрутизация в АДС", body.get("routing", {}).get("department"), "Аварийно-диспетчерская служба")

# 4. categories: дубликат существующего имени -> 409 (БД не засоряется)
check("дубликат категории",
      c.post("/api/categories", json={"name": "Водоснабжение"}).status_code, 409)

# 5. categories: несуществующий родитель -> 400 (запись не создаётся)
check("плохой parent_id",
      c.post("/api/categories", json={"name": "СмоукТестКатегория", "parent_id": 999}).status_code, 400)

# 6. rules: создание -> 201, затем удаляем запись напрямую из БД
r = c.post("/api/rules", json={"department": "Смоук.тест", "keywords": "смоуктест", "priority": 99})
check("создание правила", r.status_code, 201)
rule_id = r.json().get("id")
s = SessionLocal()
row = s.query(RoutingRule).filter(RoutingRule.id == rule_id).first()
s.delete(row)
s.commit()
s.close()
print(f"(очистка) правило #{rule_id} удалено из БД")

# 7. журнал: limit зажимается, 200
check("tickets limit=0", c.get("/api/tickets", params={"limit": 0}).status_code, 200)
check("tickets limit=999", c.get("/api/tickets", params={"limit": 999}).status_code, 200)

# 8. openapi и Swagger
check("openapi.json", c.get("/openapi.json").status_code, 200)
check("главная страница", c.get("/").status_code, 200)
check("неизвестный маршрут", c.get("/api/nothing").status_code, 404)

print()
if fails:
    print("ПРОВАЛЕНО:", fails)
    raise SystemExit(1)
print("Все проверки пройдены")