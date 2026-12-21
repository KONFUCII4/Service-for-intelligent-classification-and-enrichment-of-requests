"""Правила маршрутизации заявок на подразделения.

Правила хранятся в БД и применяются обычным детерминированным кодом:
1. все подходящие правила (привязанные к категории или сработавшие по
   ключевым словам) соревнуются по полю priority: наименьший приоритет
   (наибольший вес) побеждает, при равенстве — больше сработавших
   ключевых слов, затем больший id не учитывается (первое правило);
2. если правила не сработали — подразделение, указанное в самой категории;
3. иначе — обращение направляется диспетчеру (ручная обработка).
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

    # 1. Собираем все подходящие правила и выбираем лучшее:
    #    наименьший priority побеждает; при равенстве — больше
    #    сработавших ключевых слов; затем — более раннее правило.
    candidates: list[tuple[tuple[int, int, int], object, bool]] = []
    for idx, rule in enumerate(rules):
        by_category = bool(
            rule.category_name
            and category_name
            and rule.category_name.lower() == category_name.lower()
        )
        words = [w.strip().lower() for w in rule.keywords.split(",") if w.strip()]
        hits = sum(1 for w in words if w in lowered) if words else 0
        if by_category or hits:
            # (priority, -hits, index) — min() выбирает лучшее правило.
            candidates.append(((rule.priority, -hits, idx), rule, by_category))
    if candidates:
        _, rule, by_category = min(candidates, key=lambda c: c[0])
        if by_category:
            return {
                "department": rule.department,
                "matched_rule": f"правило #{rule.id} по категории «{rule.category_name}»",
                "reason": "категория заявки назначена правилом маршрутизации",
            }
        return {
            "department": rule.department,
            "matched_rule": f"правило #{rule.id} по ключевым словам",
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
