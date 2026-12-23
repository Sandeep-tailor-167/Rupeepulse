from datetime import date

from app.api.routes.transactions import _resolve_range


def test_preset_today():
    df, dt = _resolve_range("today", None, None)
    assert df == dt == date.today()


def test_preset_this_month():
    df, dt = _resolve_range("this_month", None, None)
    assert df.day == 1 and dt == date.today()


def test_preset_last_month():
    df, dt = _resolve_range("last_month", None, None)
    assert df.day == 1
    assert dt < date.today().replace(day=1)  # entirely in the previous month
    assert (dt.year, dt.month) == (df.year, df.month)


def test_custom_range_passthrough():
    df, dt = _resolve_range(None, date(2026, 1, 1), date(2026, 1, 31))
    assert (df, dt) == (date(2026, 1, 1), date(2026, 1, 31))
