"""Daily market brief - English, email-style. Sent by Telegram and/or Email.

- Each client gets their OWN message with their OWN stocks (clients are listed in src/clients.json).
- Optional owner copy (all stocks) to TELEGRAM_CHAT_ID.
- Every channel is optional: it is used only if its settings exist in .env.
  If nothing is configured, the brief is just logged (the DAG does not fail).
"""
import html
import json
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import pandas as pd
import requests

from src.config import get_logger
from src.mood import run_mood

logger = get_logger("daily_brief")

DISCLAIMER = "For information only - not investment advice."
SIGNATURE = os.getenv("BRIEF_SIGNATURE", "Market Brief")
CLIENTS_FILE = Path(os.getenv("CLIENTS_FILE") or Path(__file__).with_name("clients.json"))


# ---------- content ----------
def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if v != v else v          # NaN -> None


def mood_en(score) -> str:
    s = _num(score)
    if s is None:
        return "n/a"
    label = "Fear" if s <= 30 else "Greed" if s >= 70 else "Neutral"
    return f"{label} ({int(s)})"


def _rows(df: pd.DataFrame) -> list:
    last = df.sort_values("trade_date").groupby("symbol").tail(1).sort_values("symbol")
    rows = []
    for r in last.to_dict("records"):
        ret = _num(r["daily_return"])
        vr = _num(r["volume_ratio_7d"])
        rows.append({"symbol": str(r["symbol"]), "pct": 0.0 if ret is None else ret * 100,
                     "mood": mood_en(r["mood_score"]), "spike": vr is not None and vr >= 1.3})
    return rows


def _day(df: pd.DataFrame) -> str:
    return f"{pd.to_datetime(df['trade_date']).max():%a, %d %b %Y}"


def _footer() -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    return f"Prices are from the latest completed trading day. Generated {now} UTC."


def build_subject(df: pd.DataFrame) -> str:
    return f"Market brief - {_day(df)}"


def build_text(df: pd.DataFrame, name: str | None = None) -> str:
    lines = [f"Hi {name}," if name else "Hi,", "", f"Here is your market brief for {_day(df)}.", ""]
    for r in _rows(df):
        lines.append(f"{r['symbol']:<6} {r['pct']:+.1f}%   {r['mood']}" + ("   High volume" if r["spike"] else ""))
    lines += ["", _footer(), DISCLAIMER, "", f"- {SIGNATURE}"]
    return "\n".join(lines)


def build_telegram(df: pd.DataFrame, name: str | None = None, owner_copy: bool = False) -> str:
    """Telegram HTML: same structure as the email, table in a monospace block."""
    table = []
    for r in _rows(df):
        arrow = "▲" if r["pct"] >= 0 else "▼"
        table.append(f"{arrow} {r['symbol']:<6}{r['pct']:+6.1f}%  {r['mood']}" + ("  High volume" if r["spike"] else ""))
    return (
        f"<b>📊 {html.escape(build_subject(df))}</b>\n\n"
        f"{'Hi ' + html.escape(name) + ',' if name else 'Hi,'}\n\n"
        f"{'Owner copy - all stocks.' if owner_copy else 'Here is your market brief:'}\n\n<pre>{html.escape(chr(10).join(table))}</pre>\n\n"
        f"<i>{html.escape(_footer())}</i>\n<i>{html.escape(DISCLAIMER)}</i>\n\n"
        f"— {html.escape(SIGNATURE)}"
    )


def build_html(df: pd.DataFrame, name: str | None = None) -> str:
    cell = "padding:8px;border-bottom:1px solid #e2e8f0"
    rows = []
    for r in _rows(df):
        color = "#16a34a" if r["pct"] >= 0 else "#dc2626"
        rows.append(
            "<tr>"
            f"<td style='{cell}'><b>{html.escape(r['symbol'])}</b></td>"
            f"<td style='{cell};color:{color}'><b>{r['pct']:+.1f}%</b></td>"
            f"<td style='{cell}'>{html.escape(r['mood'])}</td>"
            f"<td style='{cell}'>{'High volume' if r['spike'] else ''}</td>"
            "</tr>"
        )
    greeting = f"Hi {html.escape(name)}," if name else "Hi,"
    return (
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:560px;color:#1b2a4a'>"
        f"<p>{greeting}</p><p>Here is your market brief for <b>{html.escape(_day(df))}</b>.</p>"
        "<table style='border-collapse:collapse;width:100%;text-align:left'>"
        "<tr style='background:#f1f5f9'><th style='padding:8px'>Stock</th><th style='padding:8px'>Change</th>"
        "<th style='padding:8px'>Mood</th><th style='padding:8px'>Note</th></tr>"
        + "".join(rows)
        + f"</table><p style='color:#64748b;font-size:12px'>{html.escape(_footer())}<br>{html.escape(DISCLAIMER)}</p>"
        f"<p>- {html.escape(SIGNATURE)}</p></div>"
    )


# ---------- clients ----------
def load_clients(available: set) -> list:
    """[{'name','email','telegram_chat_id','symbols'}]. Invalid entries are skipped with a warning."""
    clients = []
    if CLIENTS_FILE.exists():
        try:
            raw = json.loads(CLIENTS_FILE.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            raise ValueError(f"{CLIENTS_FILE.name} is not valid JSON: {exc}")
        if not isinstance(raw, list):
            raise ValueError(f"{CLIENTS_FILE.name} must be a list of clients")
        for i, c in enumerate(raw, 1):
            if not isinstance(c, dict) or c.get("active", True) is False:
                continue
            email = str(c.get("email") or "").strip()
            email = email if "@" in email else ""
            chat = str(c.get("telegram_chat_id") or "").strip()
            chat = chat if chat.lstrip("-").isdigit() else ""
            if not email and not chat:
                logger.warning(f"client #{i}: needs a valid email or telegram_chat_id - skipped")
                continue
            wanted = [str(s).strip().upper() for s in (c.get("symbols") or []) if str(s).strip()]
            symbols = [s for s in wanted if s in available] if wanted else sorted(available)
            unknown = [s for s in wanted if s not in available]
            if unknown:
                logger.warning(f"client #{i}: symbols not in the data were ignored: {unknown}")
            if not symbols:
                logger.warning(f"client #{i}: no valid symbols - skipped")
                continue
            clients.append({"name": str(c.get("name") or "").strip(), "email": email,
                            "telegram_chat_id": chat, "symbols": symbols})
    else:
        for e in [x.strip() for x in os.getenv("EMAIL_TO", "").split(",") if x.strip()]:
            clients.append({"name": "", "email": e, "telegram_chat_id": "", "symbols": sorted(available)})
    return clients


# ---------- sending ----------
def _redact(text: str) -> str:
    """Never let the bot token (or SMTP password) end up in logs or alerts."""
    for secret in (os.getenv("TELEGRAM_TOKEN"), os.getenv("SMTP_PASSWORD")):
        if secret:
            text = text.replace(secret, "***")
    return text


def send_telegram(chat_id: str, message_html: str):
    token = os.getenv("TELEGRAM_TOKEN")
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": message_html, "parse_mode": "HTML"},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise RuntimeError(_redact(f"Telegram request failed: {exc}")) from None
    if not resp.ok:
        try:
            reason = resp.json().get("description", "")
        except Exception:
            reason = resp.text[:100]
        raise RuntimeError(f"Telegram {resp.status_code}: {reason}")


def _connect_smtp(host, port, user, password):
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls(context=ctx)
    server.login(user, password)
    return server


def send_client_emails(items: list):
    """items: [(label, to_email, subject, text, html)] -> (sent_count, [(label, reason)]). One email each."""
    if not items:
        return 0, []
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD")
    host, port = os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", "587"))
    sender = os.getenv("EMAIL_FROM") or user
    try:
        server = _connect_smtp(host, port, user, password)
    except Exception as exc:
        logger.error(f"SMTP connection/login failed: {exc}")
        return 0, [(i[0], f"SMTP login/connection: {str(exc)[:80]}") for i in items]
    sent, failed = 0, []
    try:
        for label, to, subject, text, html_body in items:
            try:
                msg = EmailMessage()
                msg["Subject"], msg["From"], msg["To"] = subject, sender, to
                msg.set_content(text)
                msg.add_alternative(html_body, subtype="html")
                server.send_message(msg)
                sent += 1
            except Exception as exc:
                logger.error(f"Email failed for {label}: {exc}")
                failed.append((label, str(exc)[:80]))
    finally:
        try:
            server.quit()
        except Exception:
            pass
    return sent, failed


def send_brief():
    df = run_mood()
    available = set(df["symbol"].unique())
    clients = load_clients(available)
    token, owner_chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    smtp_ready = bool(os.getenv("SMTP_USER") and os.getenv("SMTP_PASSWORD"))
    subject = build_subject(df)

    planned, delivered, problems = 0, 0, []

    # owner copy: all stocks
    if token and owner_chat:
        planned += 1
        try:
            send_telegram(owner_chat, build_telegram(df, owner_copy=True))
            delivered += 1
        except Exception as exc:
            logger.error(f"owner telegram failed: {exc}")
            problems.append(("owner (telegram)", str(exc)[:80]))

    # clients: own stocks, own message
    email_items = []
    for i, c in enumerate(clients, 1):
        label = c["name"] or f"client #{i}"
        sub = pd.DataFrame(df[df["symbol"].isin(c["symbols"])])
        if c["telegram_chat_id"]:
            if token:
                planned += 1
                try:
                    send_telegram(c["telegram_chat_id"], build_telegram(sub, c["name"] or None))
                    delivered += 1
                except Exception as exc:
                    logger.error(f"telegram failed for {label}: {exc}")
                    problems.append((f"{label} (telegram)", str(exc)[:80]))
            else:
                logger.warning(f"{label}: has telegram_chat_id but TELEGRAM_TOKEN is not set")
        if c["email"]:
            if smtp_ready:
                email_items.append((label, c["email"], subject, build_text(sub, c["name"] or None),
                                    build_html(sub, c["name"] or None)))
            else:
                logger.warning(f"{label}: has an email but SMTP_USER / SMTP_PASSWORD are not set")
    planned += len(email_items)
    sent, failed = send_client_emails(email_items)
    delivered += sent
    problems += [(f"{who} (email)", why) for who, why in failed]
    logger.info(f"Daily brief: {delivered} delivered, {len(problems)} failed")

    # tell the owner if something failed (but only if her Telegram works)
    if problems and delivered and token and owner_chat:
        try:
            lines = [f"• {html.escape(who)}: {html.escape(why)}" for who, why in problems]
            send_telegram(owner_chat, "⚠️ Daily brief - these deliveries failed:\n" + "\n".join(lines))
        except Exception:
            pass

    if planned == 0:
        logger.warning("No channel configured - brief not sent. Brief text:\n" + build_text(df))
    elif delivered == 0:
        raise RuntimeError(f"Daily brief was not delivered. Problems: {[p[0] for p in problems]}")
    return build_text(df)


if __name__ == "__main__":
    print(send_brief())