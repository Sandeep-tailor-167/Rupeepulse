"""Advisory agent: answers dashboard questions with deterministic math over
the user's real data (spending, budgets, bills, income, savings goal).

Intent order matters — 'what if' phrasing is checked before generic
spending questions. When no rule matches, Granite (Ollama) is asked with a
compact financial context; if it's unavailable we return a helpful fallback
pointing at the live figures.
"""
import json
import logging
import re
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.services.budget_service import days_left_in_month, projected_savings
from app.services.profile_service import income_summary, month_key, profile_summary
from app.services.transaction_service import month_bounds, spending_totals

logger = logging.getLogger(__name__)

_INR = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_PCT = re.compile(r"(\d{1,3})\s*%")


def _fmt(v: Decimal | float | int) -> str:
    """Indian-grouped currency, e.g. ₹12,34,567."""
    n = int(Decimal(str(v)))
    s = str(abs(n))
    if len(s) <= 3:
        grouped = s
    else:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.append(head[-2:])
            head = head[:-2]
        parts.append(head)
        grouped = ",".join(reversed(parts)) + "," + tail
    return ("-" if n < 0 else "") + "₹" + grouped


def _last_month_bounds(today: date) -> tuple[date, date]:
    first = today.replace(day=1)
    prev_end = first - timedelta(days=1)
    return month_bounds(prev_end)


def _match_category(question: str, categories: list[str]) -> str | None:
    q = question.lower()
    best = None
    for cat in categories:
        # match on a distinctive word of the category (>=4 chars)
        words = [w for w in re.split(r"[^a-z]+", cat.lower()) if len(w) >= 4]
        if any(w in q for w in words):
            if best is None or len(cat) > len(best):
                best = cat
    return best


def _context(db: Session, user_id: int) -> dict:
    return profile_summary(db, user_id)


def answer(db: Session, user_id: int, question: str) -> dict:
    """Returns {answer, breakdown: [{label, amount}], delta, source}."""
    q = (question or "").strip()
    ql = q.lower()
    if not q:
        return {"answer": "Ask me something about your spending — e.g. \"why did I spend more this month?\"",
                "breakdown": [], "delta": None, "source": "rules"}

    ctx = _context(db, user_id)
    today = date.today()
    spent_now = spending_totals(db, user_id, *month_bounds(today))
    prev_start, prev_end = _last_month_bounds(today)
    spent_prev = spending_totals(db, user_id, prev_start, prev_end)
    cats = sorted(set(spent_now) | set(spent_prev))
    days_left = days_left_in_month(today)
    proj = projected_savings(db, user_id, today)
    income = income_summary(db, user_id)
    monthly_income = Decimal(str(income["confirmed_monthly_income"] or income["estimated_monthly_income"] or 0))

    # ---- what-if: reduce a category by N% ----
    m = re.search(r"reduce\s+(.+?)\s+by\s+(\d{1,3})\s*%", ql)
    if m or ("reduce" in ql and "what if" in ql):
        cat = _match_category(m.group(1) if m else ql, cats) or _match_category(ql, cats)
        pct = Decimal(str(int(m.group(2)))) if m else Decimal("20")
        if cat is None:
            top = max(cats, key=lambda c: spent_now.get(c, Decimal(0)), default=None)
            if top:
                cat = top
                pct = Decimal("20")
        if cat:
            base = spent_now.get(cat, Decimal("0"))
            saving = (base * pct / Decimal(100)).quantize(Decimal("1"))
            remaining_days = max(days_left, 1)
            daily_gain = (saving / Decimal(remaining_days)).quantize(Decimal("1"))
            new_proj = proj + saving
            return {
                "answer": (f"Cutting {cat} by {pct}% saves ~{_fmt(saving)} this month "
                           f"({_fmt(daily_gain)}/day over the next {days_left} days). "
                           f"Projected savings move from {_fmt(proj)} to {_fmt(new_proj)}."),
                "breakdown": [
                    {"label": f"{cat} cut ({pct}%)", "amount": str(-saving)},
                    {"label": "Projected savings", "amount": str(new_proj)},
                ],
                "delta": f"+{_fmt(saving)}",
                "source": "rules",
            }

    # ---- what-if: save ₹N every day ----
    m = _INR.search(q)
    if m and re.search(r"(every day|daily|per day|each day| everyday)", ql):
        daily = Decimal(m.group(1).replace(",", ""))
        extra = (daily * Decimal(days_left)).quantize(Decimal("1"))
        goal = Decimal(str(ctx.get("savings_goal") or 0))
        gap = goal - proj if goal else None
        verdict = ""
        if gap is not None and gap > 0:
            verdict = (f" That closes {_fmt(min(extra, gap))} of your "
                       f"{_fmt(gap)} goal gap." if extra >= gap else
                       f" That covers {_fmt(extra / gap * 100):.0f}% of your {_fmt(gap)} goal gap.")
        return {
            "answer": (f"Saving {_fmt(daily)} every day for the next {days_left} days adds "
                       f"~{_fmt(extra)}.{verdict}"),
            "breakdown": [
                {"label": f"{_fmt(daily)}/day × {days_left} days", "amount": str(extra)},
                {"label": "Projected savings", "amount": str(proj + extra)},
            ],
            "delta": f"+{_fmt(extra)}",
            "source": "rules",
        }

    # ---- can I afford ₹X ----
    if re.search(r"afford|purchase|buy|spend\s+₹", ql) and m:
        price = Decimal(m.group(1).replace(",", ""))
        safe_today = proj / Decimal(max(days_left, 1)) if days_left else Decimal("0")
        after = proj - price
        breakdown = []
        for a in ctx.get("accounts", []):
            if a.get("latest_balance") is not None:
                breakdown.append({"label": f"{a['name']} balance", "amount": str(a["latest_balance"])})
        breakdown.append({"label": "Projected savings after purchase", "amount": str(after)})
        if after >= 0 and price <= safe_today * 7:
            ans = (f"Yes — {_fmt(price)} fits comfortably: your safe daily spend is "
                   f"~{_fmt(safe_today)} and projected savings stay positive at {_fmt(after)}.")
        elif after >= 0:
            ans = (f"It's tight but doable — {_fmt(price)} leaves {_fmt(after)} projected "
                   f"savings. Safe daily spend is only ~{_fmt(safe_today)} right now.")
        else:
            ans = (f"Probably not this month — {_fmt(price)} would push projected savings "
                   f"to {_fmt(after)}. Consider waiting or cutting a category first.")
        return {"answer": ans, "breakdown": breakdown,
                "delta": _fmt(-price), "source": "rules"}

    # ---- why did I spend more ----
    if re.search(r"(spend|spent|spending).*(more|higher|increase|up)|why.*(more|higher)", ql):
        cur = sum(spent_now.values(), Decimal("0"))
        prev = sum(spent_prev.values(), Decimal("0"))
        diff = cur - prev
        deltas = []
        for cat in cats:
            d = spent_now.get(cat, Decimal("0")) - spent_prev.get(cat, Decimal("0"))
            if d > 0:
                deltas.append((cat, d))
        deltas.sort(key=lambda x: x[1], reverse=True)
        top = ", ".join(f"{c} (+{_fmt(d)})" for c, d in deltas[:3]) or "no single category stands out"
        direction = "more" if diff >= 0 else "less"
        return {
            "answer": (f"{month_key(today)} spending is {_fmt(abs(diff))} {direction} than last month "
                       f"(now {_fmt(cur)} vs {_fmt(prev)}). Biggest increases: {top}. "
                       f"{ctx.get('transaction_count', 0)} transactions so far."),
            "breakdown": [{"label": c, "amount": str(d)} for c, d in deltas[:5]],
            "delta": _fmt(diff) if diff >= 0 else _fmt(diff),
            "source": "rules",
        }

    # ---- generic spending / summary ----
    if re.search(r"(how much|summary|overview|spending|spent|expense)", ql):
        top = sorted(spent_now.items(), key=lambda x: x[1], reverse=True)[:5]
        return {
            "answer": (f"This month: {_fmt(ctx.get('total_expense'))} spent across "
                       f"{ctx.get('transaction_count', 0)} transactions, projected savings "
                       f"{_fmt(proj)} with {_fmt(monthly_income)} monthly income."),
            "breakdown": [{"label": c, "amount": str(v)} for c, v in top],
            "delta": None,
            "source": "rules",
        }

    # ---- Granite fallback ----
    try:
        from app.agents import granite_client
        if granite_client.available():
            context = {
                "month": ctx.get("month"),
                "total_expense": str(ctx.get("total_expense")),
                "transaction_count": ctx.get("transaction_count"),
                "projected_savings": str(proj),
                "monthly_income": str(monthly_income),
                "days_left": days_left,
                "top_categories": [
                    {"category": c, "spent": str(v)}
                    for c, v in sorted(spent_now.items(), key=lambda x: x[1], reverse=True)[:8]
                ],
                "upcoming_bills": [
                    {"name": b["name"], "amount": str(b["amount"]), "next_due": str(b.get("next_due_date"))}
                    for b in ctx.get("upcoming_bills", [])[:5]
                ],
            }
            system = (
                "You are RupeePulse, a careful personal-finance advisor for an Indian "
                "user (INR). Answer briefly (2-4 sentences) using ONLY the provided "
                "financial context — never invent numbers. Be concrete and actionable."
            )
            user = f"CONTEXT (JSON):\n{json.dumps(context)}\n\nQUESTION: {q}"
            raw = granite_client._chat(system, user)
            return {"answer": raw.strip() or "Granite returned an empty answer.",
                    "breakdown": [], "delta": None, "source": "granite"}
    except Exception as exc:  # noqa: BLE001
        logger.info("granite advisor fallback unavailable: %s", exc)

    return {
        "answer": ("I can answer questions like \"why did I spend more this month?\", "
                   "\"what if I reduce food by 20%?\", \"what if I save ₹100 every day?\", "
                   "or \"can I afford ₹5000?\" — all computed from your live data. "
                   "(The Granite LLM is offline, so rule-based answers only right now.)"),
        "breakdown": [], "delta": None, "source": "rules",
    }
