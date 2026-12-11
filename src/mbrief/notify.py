"""Delivery to Telegram, Discord, Slack and email. Tokens come from the environment and
are never printed. A channel that fails is reported and the others still go out."""
from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

TELEGRAM_LIMIT, DISCORD_LIMIT = 4000, 1900


def chunks(text: str, limit: int) -> list[str]:
    """Split on blank lines, then on lines, so no message exceeds `limit` characters."""
    out, cur = [], ""
    for para in text.split("\n\n"):
        piece = para if not cur else "\n\n" + para
        if len(cur) + len(piece) <= limit:
            cur += piece
            continue
        if cur:
            out.append(cur)
        cur = ""
        for line in para.split("\n"):
            while len(line) > limit:
                out.append(line[:limit])
                line = line[limit:]
            piece = line if not cur else "\n" + line
            if len(cur) + len(piece) > limit:
                out.append(cur)
                cur = line
            else:
                cur += piece
    if cur:
        out.append(cur)
    return out


def _post(url: str, post=None, **kw):
    if post is None:
        import requests
        post = requests.post
    r = post(url, timeout=20, **kw)
    if getattr(r, "status_code", 200) >= 300:
        raise RuntimeError(f"HTTP {r.status_code}")


def telegram(cfg: dict, html_text: str, post=None) -> None:
    url = f"https://api.telegram.org/bot{cfg['token']}/sendMessage"
    for part in chunks(html_text, TELEGRAM_LIMIT):
        _post(url, post, json={"chat_id": cfg["chat_id"], "text": part, "parse_mode": "HTML",
                               "disable_web_page_preview": True})


def discord(cfg: dict, md_text: str, post=None) -> None:
    for part in chunks(md_text.replace("<sub>", "").replace("</sub>", ""), DISCORD_LIMIT):
        _post(cfg["url"], post, json={"content": part, "flags": 4})        # 4 = no link embeds


def slack(cfg: dict, text: str, post=None) -> None:
    _post(cfg["url"], post, json={"text": text, "unfurl_links": False})


def email(cfg: dict, subject: str, html_page: str, text: str, smtp=None) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, cfg["sender"], cfg["to"]
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html_page, "html", "utf-8"))
    smtp = smtp or smtplib.SMTP_SSL
    with smtp(cfg["host"], cfg["port"], timeout=30) as s:
        s.login(cfg["sender"], cfg["password"])
        s.sendmail(cfg["sender"], [a.strip() for a in cfg["to"].split(",") if a.strip()], msg.as_string())


def send_all(settings, brief: dict, render, post=None, smtp=None) -> dict:
    """Send to every configured channel. Returns {channel: 'sent' | 'failed: ...'}."""
    status = {}
    for ch in settings.active_channels():
        cfg = settings.channels[ch]
        try:
            if ch == "telegram":
                telegram(cfg, render.html_doc(brief), post)
            elif ch == "discord":
                discord(cfg, render.markdown(brief), post)
            elif ch == "slack":
                slack(cfg, render.plain(brief), post)
            elif ch == "email":
                email(cfg, brief["title"], render.html_doc(brief, full_page=True), render.plain(brief), smtp)
            status[ch] = "sent"
        except Exception as e:  # noqa: BLE001 - one channel failing must not stop the others
            status[ch] = f"failed: {type(e).__name__}"
    return status
