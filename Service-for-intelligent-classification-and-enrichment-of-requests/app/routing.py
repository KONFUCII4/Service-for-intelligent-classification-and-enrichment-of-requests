"""Правила маршрутизации заявок на подразделения.

Правила хранятся в БД и применяются обычным детерминированным кодом:
1. правило, привязанное к определённой категории;
2. правило по ключевым словам (наибольший приоритет = наименьшее число);
3. подразделение, указанное в самой категории;
4. иначе — обращение направляется диспетчеру (ручная обработка).
"""
from .models import Category, RoutingRule

# Подразделение по умолчанию для необработанных/неоднозначных заявок.
DEFAULT_DEPARTMENT = "Отдел работы с обращениями (диспетчерская)"


def apply_routing(session, text: str, category_name: str | None) -> dict:
    """Возвращает {"department", "matched_rule", "reason"}."""
    lowered = text.lower()
    rules = (
        session.query(RoutingRule)
        .order_by(RoutingRule.priority, RoutingRule.id)
        .all()
    )

    # 1. Правила, привязанные к категории.
    if category_name:
        for rule in rules:
            if rule.category_name and rule.category_name.lower() == category_name.lower():
                return {
                    "department": rule.department,
                    "matched_rule": f"правило #{rule.id} по категории «{rule.category_name}»",
                    "reason": "категория заявки назначена правилом маршрутизации",
                }

    # 2. Правила по ключевым словам.
    best_rule, best_hits = None, 0
    for rule in rules:
        if rule.category_name or not rule.keywords:
            continue
        words = [w.strip().lower() for w in rule.keywords.split(",") if w.strip()]
        hits = sum(1 for w in words if w in lowered)
        if hits > best_hits:
            best_rule, best_hits = rule, hits
    if best_rule is not None:
        return {
            "department": best_rule.department,
            "matched_rule": f"правило #{best_rule.id} по ключевым словам",
            "reason": "в тексте заявки найдены ключевые слова правила",
        }

    # 3. Подразделение самой категории.
    if category_name:
        cat = session.query(Category).filter(Category.name == category_name).first()
        if cat and cat.department:
            return {
                "department": cat.department,
                "matched_rule": None,
                "reason": "подразделение указано в справочнике категорий",
            }

    # 4. Направляем диспетчеру.
    return {
        "department": DEFAULT_DEPARTMENT,
        "matched_rule": None,
        "reason": "правила не сработали — заявка направляется на ручную обработку диспетчеру",
    }
