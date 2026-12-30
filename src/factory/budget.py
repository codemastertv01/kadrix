"""Every paid API call goes through here."""

import json
from datetime import datetime

from sqlmodel import func, select

from factory.channel_config import load_config
from factory.db import Spend, session
from factory.settings import get_settings
from factory.timeutil import TASHKENT, to_utc_naive


class PaidCallRefused(RuntimeError):
    pass


class BudgetExceeded(PaidCallRefused):
    pass


def month_start_utc(now: datetime | None = None) -> datetime:
    now = now or datetime.now(TASHKENT)
    local = now.astimezone(TASHKENT).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return to_utc_naive(local)


def month_spent(channel_id: str) -> float:
    with session() as s:
        total = s.exec(
            select(func.sum(Spend.amount_usd)).where(
                Spend.channel_id == channel_id, Spend.created_at >= month_start_utc()
            )
        ).one()
    return float(total or 0.0)


def usage_ratio(channel_id: str) -> float:
    cap = load_config(channel_id).budget.monthly_cap_usd
    return 1.0 if cap <= 0 else month_spent(channel_id) / cap


def economy_mode(channel_id: str) -> bool:
    """Economy = no Veo. Active in DRY_RUN never (fakes are free), or when cap reached."""
    return usage_ratio(channel_id) >= 1.0


# ---- one-off owner permission ("ruxsat" in Telegram) ---------------------------------------------
# A grant allows ONE service for ONE channel up to a dollar amount for a short time; every recorded
# spend is taken off it and the caller revokes it when the job ends. DRY_RUN still blocks everything.
def _grant_key(channel_id: str, service: str) -> str:
    return f"paid_grant:{channel_id}:{service}"


def grant(channel_id: str, service: str, usd: float, ttl_s: int = 3600) -> None:
    import time

    from factory.db import kv_set

    kv_set(_grant_key(channel_id, service), json.dumps({"left": round(usd, 4), "exp": time.time() + ttl_s}))


def revoke(channel_id: str, service: str) -> None:
    from factory.db import kv_set

    kv_set(_grant_key(channel_id, service), "")


def grant_left(channel_id: str, service: str) -> float:
    import time

    from factory.db import kv_get

    raw = kv_get(_grant_key(channel_id, service))
    try:
        g = json.loads(raw) if raw else None
    except ValueError:
        return 0.0
    if not g or g.get("exp", 0) < time.time():
        return 0.0
    return float(g.get("left", 0.0))


def authorize(channel_id: str, service: str, est_cost_usd: float) -> None:
    """Raise unless this paid call is allowed. Call BEFORE the real request."""
    s = get_settings()
    if s.dry_run:
        raise PaidCallRefused("DRY_RUN=true: pullik chaqiruv o'chirilgan")
    if not s.allow_paid:
        left = grant_left(channel_id, service)
        if left <= 0:
            raise PaidCallRefused(f"{service}: egasining ruxsati yo'q (--allow-paid yoki «ruxsat»)")
        if est_cost_usd > left + 1e-6:
            raise PaidCallRefused(f"{service}: ruxsat etilgan summa ${left:.2f}, kerak ${est_cost_usd:.2f}")
    cap = load_config(channel_id).budget.monthly_cap_usd
    spent = month_spent(channel_id)
    if spent + est_cost_usd > cap:
        raise BudgetExceeded(
            f"{service}: oylik limit ${cap:.2f}, sarflangan ${spent:.2f}, kerak ${est_cost_usd:.2f}"
        )


def record(channel_id: str, service: str, amount_usd: float, note: str = "") -> None:
    left = grant_left(channel_id, service)
    if left > 0:
        import time

        from factory.db import kv_get, kv_set

        g = json.loads(kv_get(_grant_key(channel_id, service)))
        g["left"] = round(max(left - amount_usd, 0.0), 4)
        if g["left"] <= 0:
            g["exp"] = time.time() - 1
        kv_set(_grant_key(channel_id, service), json.dumps(g))
    with session() as s:
        s.add(Spend(channel_id=channel_id, service=service, amount_usd=amount_usd, note=note))
        s.commit()
