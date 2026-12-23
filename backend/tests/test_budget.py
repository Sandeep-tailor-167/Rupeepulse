from datetime import date
from decimal import Decimal

from app.database.models import Budget, User
from app.services.budget_service import rollover_allocations, safe_daily_amount


def test_rollover_flags_overspend_without_silent_move():
    spent = {"Food": Decimal("3500"), "Travel": Decimal("500")}
    budgets = {"Food": Decimal("3000"), "Travel": Decimal("1500"), "Other": Decimal("1000")}
    out = rollover_allocations(spent, budgets)
    assert out["Food"]["overspent"] == Decimal("500")
    assert out["Food"]["remaining"] == Decimal("-500")
    assert out["Travel"]["remaining"] == Decimal("1000")
    # Other untouched — no silent reallocation
    assert out["Other"]["spent"] == Decimal("0")


def test_safe_daily_amount():
    assert safe_daily_amount(Decimal("3850"), 10) == Decimal("385")
    assert safe_daily_amount(Decimal("100"), 0) == Decimal("0")
