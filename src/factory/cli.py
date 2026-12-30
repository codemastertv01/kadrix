import json
import os
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from factory.doctor import run_checks
from factory.logging import setup_logging
from factory.settings import get_settings

app = typer.Typer(help="YouTube AI Factory", no_args_is_help=True)
channel_app = typer.Typer(help="Kanallar (multi-account)", no_args_is_help=True)
schedule_app = typer.Typer(help="Jadval", no_args_is_help=True)
slot_app = typer.Typer(help="Slotlar", no_args_is_help=True)
app.add_typer(channel_app, name="channel")
app.add_typer(schedule_app, name="schedule")
app.add_typer(slot_app, name="slot")
telegram_app = typer.Typer(help="Telegram bot", no_args_is_help=True)
app.add_typer(telegram_app, name="telegram")


@app.callback()
def main(
    allow_paid: Annotated[
        bool,
        typer.Option("--allow-paid", help="Egasining ruxsati: pullik API (DRY_RUN=false bo'lsa ham kerak)"),
    ] = False,
) -> None:
    s = get_settings()
    if allow_paid:
        s.allow_paid = True
    setup_logging(s.log_file, s.secret_values)


def _err(msg: str) -> None:
    typer.secho(msg, fg="red", err=True)
    raise typer.Exit(1)


@app.command()
def doctor() -> None:
    """Muhit va sozlamalarni tekshiradi (qiymatlarni ko'rsatmaydi)."""
    checks = run_checks(get_settings())
    failed = False
    for c in checks:
        if c.ok:
            mark = "\033[32m✔\033[0m"
        elif c.required:
            mark = "\033[31m✘\033[0m"
        else:
            mark = "\033[33m!\033[0m"
        typer.echo(f" {mark} {c.name}" + (f"  ({c.detail})" if c.detail else ""))
        failed |= (not c.ok) and c.required
    raise typer.Exit(1 if failed else 0)


# ---------------- channels ----------------
@channel_app.command("add")
def channel_add(id: Annotated[str | None, typer.Option(help="Lokal nom (slug)")] = None) -> None:
    """Brauzer orqali Google OAuth -> kanalni ulash."""
    from factory.channels import add_channel

    try:
        ch = add_channel(id)
    except FileNotFoundError as e:
        _err(str(e))
    typer.secho(f"Ulandi: {ch.title} ({ch.youtube_channel_id}) -> id={ch.id}", fg="green")
    typer.echo(f"Sozlamalar: config/channels/{ch.id}.yaml")


@channel_app.command("list")
def channel_list() -> None:
    from factory.channels import list_channels

    rows = list_channels()
    if not rows:
        typer.echo("Kanal yo'q. `factory channel add`")
    for c in rows:
        typer.echo(f"{c.id:20} {c.youtube_channel_id:26} {c.title}")


@channel_app.command("remove")
def channel_remove(channel_id: str, yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Kanalni tizimdan to'liq chiqarish: token, navbatdagi videolar, sozlama (arxivga).
    YouTube'dagi kanal va videolarga tegmaydi."""
    from factory.channel_config import config_path
    from factory.channels import delete_channel

    if not config_path(channel_id).exists():
        typer.secho(f"{channel_id} topilmadi", fg="red")
        raise typer.Exit(1)
    if not yes and not typer.confirm(f"{channel_id} tizimdan o'chirilsinmi? (YouTube'ga tegilmaydi)"):
        raise typer.Exit()
    r = delete_channel(channel_id)
    typer.secho(f"O'chirildi. Navbatdan {r['removed_slots']} ta video olib tashlandi.", fg="green")
    if r["archived_config"]:
        typer.echo(f"Sozlama arxivda: {r['archived_config']}")


@app.command()
def dna(
    channel_id: str,
    apply: Annotated[bool, typer.Option(help="Tavsiyalarni sozlamalarga qo'llash")] = True,
) -> None:
    """Kanal DNK: videolarni ko'rib qahramon, uslub, ovoz va formatni o'rganadi."""
    from factory.analysis.dna import analyze

    d = analyze(channel_id, apply=apply)
    typer.secho(d["summary"], fg="green")
    ch = d.get("character") or {}
    if ch.get("present"):
        typer.echo("Qahramon: " + ch.get("prompt", ""))
    typer.echo(f"Tavsiya: {d['recommend']}")


# ---------------- audit ----------------
@app.command()
def audit(channel_id: str) -> None:
    """Kanal auditi -> reports/<kanal>/audit-YYYY-MM-DD.{json,md}"""
    from factory.analysis.audit import run_audit

    jp, mp = run_audit(channel_id)
    typer.secho(f"JSON: {jp}\nHisobot: {mp}", fg="green")


# ---------------- schedule ----------------
@schedule_app.command("show")
def schedule_show(channel_id: str, days: int = 14) -> None:
    from factory.channel_config import load_config
    from factory.schedule.slots import upcoming
    from factory.timeutil import fmt_local

    cfg = load_config(channel_id).schedule
    typer.echo(f"Tasdiqlash: {cfg.approval} (fallback: {cfg.approval_fallback}), {cfg.timezone}")
    for r in cfg.rules:
        typer.echo(f"  {r.format:5} kunlar={r.weekdays} vaqt={r.times}")
    for x in upcoming(channel_id, days):
        typer.echo(
            f"{x.id}  {fmt_local(x.publish_at, cfg.timezone)}  {x.format:5} {x.status:10} {x.title[:50]}"
        )


@schedule_app.command("regen")
def schedule_regen(channel_id: str, days: int = 14) -> None:
    from factory.schedule.slots import regenerate

    typer.echo(regenerate(channel_id, days))


@schedule_app.command("edit")
def schedule_edit(channel_id: str) -> None:
    """$EDITOR da YAML ni ochadi, saqlashda tekshiradi, keyin slotlarni yangilaydi."""
    from factory.channel_config import config_path, parse_config_text
    from factory.schedule.slots import regenerate

    p = config_path(channel_id)
    text = p.read_text("utf-8")
    editor = os.environ.get("EDITOR", "nano")
    while True:
        with tempfile.NamedTemporaryFile("w+", suffix=".yaml", delete=False) as f:
            f.write(text)
        subprocess.run([editor, f.name], check=False)
        new = Path(f.name).read_text("utf-8")
        os.unlink(f.name)
        try:
            parse_config_text(new, channel_id)
            break
        except Exception as e:  # noqa: BLE001
            typer.secho(f"Xato: {e}", fg="red")
            if not typer.confirm("Qayta tahrirlaysizmi?", default=True):
                raise typer.Exit(1) from None
            text = new
    p.write_text(new, "utf-8")
    typer.echo(regenerate(channel_id))


# ---------------- slots / production ----------------
@slot_app.command("create")
def slot_create(
    channel_id: str,
    at: Annotated[str, typer.Option(help="'YYYY-MM-DD HH:MM' Toshkent")],
    format: str = "short",
) -> None:
    """Qo'lda bitta slot (sinov uchun)."""
    from factory.db import PublishSlot, session
    from factory.timeutil import TASHKENT, to_utc_naive

    local = datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=TASHKENT)
    slot = PublishSlot(channel_id=channel_id, format=format, publish_at=to_utc_naive(local))
    with session() as s:
        s.add(slot)
        s.commit()
    typer.echo(slot.id)


@slot_app.command("list")
def slot_list(channel_id: str | None = None, days: int = 14) -> None:
    from factory.schedule.slots import upcoming
    from factory.timeutil import fmt_local

    for x in upcoming(channel_id, days):
        typer.echo(
            f"{x.id}  {x.channel_id:16} {fmt_local(x.publish_at)}  {x.format:5} "
            f"{x.status:10} {x.step:10} {x.error[:60]}"
        )


@app.command()
def produce(
    slot_id: str,
    until: Annotated[str | None, typer.Option(help="Shu qadamgacha (masalan storyboard)")] = None,
) -> None:
    """Bitta slot uchun videoni tayyorlash."""
    from factory.pipeline import STEPS, Production, QAFailed, get_slot, save_slot

    if until and until not in STEPS:
        _err(f"--until quyidagilardan biri: {', '.join(STEPS)}")
    slot = get_slot(slot_id)
    if slot.status == "planned":
        slot.status = "producing"
    try:
        Production(slot).run(until=until, on_step=lambda n: (save_slot(slot), typer.echo(f"  ✔ {n}")))
    except QAFailed as e:
        slot.status, slot.error = "failed", str(e)
        save_slot(slot)
        _err(f"QA o'tmadi: {e}")
    if not until or until == STEPS[-1]:
        slot.status = "review"
    save_slot(slot)
    typer.secho(f"Tayyor: production/{slot_id}/", fg="green")


@app.command()
def review(slot_id: str) -> None:
    """Telegramga tasdiqlash uchun yuborish."""
    from factory.publish.approval import send_for_review

    send_for_review(slot_id)
    typer.echo("Yuborildi")


@app.command()
def approve(slot_id: str, decision: str = "approved") -> None:
    """Telegramsiz qaror: approved | regenerate | skipped"""
    from factory.publish.approval import apply_decision

    typer.echo(apply_decision(slot_id, decision))


@app.command()
def publish(slot_id: str) -> None:
    """Private + publishAt bilan yuklash (YOUTUBE_UPLOAD=true bo'lsa real)."""
    from factory.publish.publisher import publish_slot

    typer.echo(publish_slot(slot_id))


@app.command("run-due")
def run_due_cmd(
    lead_hours: Annotated[
        float | None, typer.Option(help="Sinov: shu soat ichidagi hamma slotlarni tayyorlash")
    ] = None,
) -> None:
    """Jadval bo'yicha bitta 'tick' (systemd timer har 10 daqiqada)."""
    from factory.channels import list_channels
    from factory.orchestrator import AlreadyRunning, run_due
    from factory.reports.alerts import run_alerts, run_daily_audits, run_scheduled_reports

    try:
        stats = run_due(lead_hours)
    except AlreadyRunning as e:
        typer.echo(str(e))
        raise typer.Exit(0) from None
    real = [c.id for c in list_channels()]
    if real:
        stats["audits"] = len(run_daily_audits(real))
        stats["reports"] = len(run_scheduled_reports(real))
        run_alerts(real)
    typer.echo(json.dumps(stats))


@app.command()
def report(kind: str, channel_id: str, send: bool = False) -> None:
    """Hisobot: daily | weekly | monthly | yearly"""
    from factory.reports.base import run_report

    if kind not in ("daily", "weekly", "monthly", "yearly"):
        _err("kind: daily | weekly | monthly | yearly")
    p = run_report(channel_id, kind, send=send)  # type: ignore[arg-type]
    typer.echo(p.read_text("utf-8"))


@app.command()
def budget(channel_id: str) -> None:
    from factory import budget as b
    from factory.channel_config import load_config

    cap = load_config(channel_id).budget.monthly_cap_usd
    spent = b.month_spent(channel_id)
    typer.echo(f"Bu oy: ${spent:.2f} / ${cap:.2f}  ({'ekonom' if b.economy_mode(channel_id) else 'normal'})")


@telegram_app.command("setup")
def telegram_setup(wait: int = 180) -> None:
    """Token .env da bo'lsa: botni tekshiradi, /start ni kutib chat ID ni .env ga yozadi."""
    from factory.notify.telegram import TelegramClient, TelegramError, discover_chat_id, set_env_value

    s = get_settings()
    if not s.telegram_bot_token:
        _err("TELEGRAM_BOT_TOKEN .env da yo'q. @BotFather -> /newbot -> tokenni .env ga qo'ying.")
    tg = TelegramClient(chat_id="")
    try:
        me = tg.get_me()
    except TelegramError:
        _err("Token noto'g'ri yoki internet yo'q. BotFather'dan tokenni qayta nusxalang.")
    typer.secho(f"Bot topildi: @{me['username']}", fg="green")
    typer.echo(
        f"Endi Telegramda https://t.me/{me['username']} ni oching va /start yozing ({wait} s kutaman)..."
    )
    found = discover_chat_id(tg, wait)
    if not found:
        _err("/start kelmadi. Qayta urinib ko'ring.")
    chat_id, name = found
    set_env_value("TELEGRAM_CHAT_ID", chat_id)
    tg.chat_id = chat_id
    tg.send(
        f"✅ Salom, {name}! YouTube AI Factory ulandi.\n"
        "Videolar tasdiqlash uchun va hisobotlar shu yerga keladi."
    )
    typer.secho("Chat ID .env ga yozildi, sinov xabari yuborildi.", fg="green")


@telegram_app.command("test")
def telegram_test() -> None:
    """Sinov xabari."""
    from factory.notify.telegram import TelegramClient

    tg = TelegramClient()
    if not tg.enabled:
        _err("Telegram sozlanmagan: `factory telegram setup`")
    tg.send("🔔 Sinov xabari: YouTube AI Factory ishlayapti.")
    typer.echo("Yuborildi")


@app.command()
def montaj(port: int = 8001) -> None:
    """Montaj Pro muharriri (subtitr, uslublar, CTA, muqova) — ./montaj ichidagi nusxa."""
    import sys

    from factory.media.montaj_pro import home

    s = get_settings()
    os.environ.setdefault("KADRIX_STUDIO_URL", f"http://127.0.0.1:{s.panel_port}/studio")
    typer.secho(f"Montaj Pro: http://127.0.0.1:{port}/", fg="green")
    env = {**os.environ, "PORT": str(port)}
    subprocess.run([sys.executable, str(home() / "app.py")], cwd=home(), env=env, check=False)


@app.command()
def panel(
    url: Annotated[str | None, typer.Option(help="Ommaviy HTTPS manzil (Telegram Mini App uchun)")] = None,
    tunnel: Annotated[bool, typer.Option(help="cloudflared quick tunnel ochish")] = False,
    host: str = "127.0.0.1",
) -> None:
    """Boshqaruv paneli: brauzerda va Telegram ichida (Mini App)."""
    import secrets
    import shutil

    import uvicorn

    from factory.db import kv_set
    from factory.notify.telegram import TelegramClient, TelegramError, set_env_value

    s = get_settings()
    if not s.panel_key:
        s.panel_key = secrets.token_urlsafe(24)
        set_env_value("PANEL_KEY", s.panel_key)
    port = s.panel_port
    typer.secho(f"Kompyuterda oching: http://127.0.0.1:{port}/app?key={s.panel_key}", fg="green")
    typer.secho(f"Studio (timeline, upscale): http://127.0.0.1:{port}/studio?key={s.panel_key}", fg="green")

    if s.telegram_bot_token:
        try:  # landing page "Start in Telegram" link
            kv_set("bot_username", TelegramClient().get_me().get("username", ""))
        except (TelegramError, OSError, AttributeError):
            pass

    def publish(public: str) -> None:
        typer.secho(f"Sayt: {public}/   Panel: {public}/app", fg="green")
        public = public + "/app"
        kv_set("panel_url", public)
        tg = TelegramClient()
        if tg.token:
            try:
                tg.set_menu_button(public)
                typer.secho(f"Telegram Mini App: {public}  (botdagi '📱 Panel' tugmasi)", fg="green")
                from factory.bot import announce_panel

                announce_panel()
            except TelegramError as e:
                typer.secho(f"Telegram menyu tugmasi o'rnatilmadi: {e}", fg="yellow")

    if url:
        if not url.startswith("https://"):
            _err("Telegram Mini App faqat https:// manzil bilan ishlaydi")
        publish(url.rstrip("/"))
    elif tunnel or s.public_url or s.cloudflare_tunnel_token:
        from factory.panel import tunnel as tun

        if s.cloudflare_tunnel_token and not s.public_url:
            _err("CLOUDFLARE_TUNNEL_TOKEN bilan PUBLIC_URL ham kerak (masalan https://panel.example.com)")
        if (s.cloudflare_tunnel_token or not s.public_url) and not shutil.which("cloudflared"):
            _err("cloudflared topilmadi. README: 'Telegram Mini App' bo'limi.")
        mode = "doimiy" if s.public_url else "vaqtinchalik (har ishga tushishda o'zgaradi)"
        typer.secho(f"Tunnel: {mode}", fg="green")
        tun.start(port, publish, token=s.cloudflare_tunnel_token, public_url=s.public_url)
    from factory.bot import start_background

    start_background()  # Telegram bot (registration, buttons) long-polls inside this process
    from factory.reports.alerts import start_audit_loop

    start_audit_loop()  # daily audit at 08:00 Tashkent even without the systemd timer
    uvicorn.run("factory.panel.app:app", host=host, port=port, log_level="warning")
