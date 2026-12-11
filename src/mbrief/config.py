"""Settings, read from the environment so a fork needs no code changes.

In a fork they come from Settings -> Secrets and variables -> Actions:
  variables  WATCHLIST, BRIEF_LANG, HORIZON_DAYS
  secrets    SEC_CONTACT_EMAIL, the notification tokens, and optionally LLM_API_KEY
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

DEFAULT_WATCHLIST = "SPX,NDX,AAPL,NVDA,TSLA"
_TICKER = re.compile(r"^\^?[A-Z][A-Z0-9.\-]{0,9}$")


def parse_watchlist(raw: str) -> list[str]:
    """'spx, aapl;NVDA' -> ['SPX', 'AAPL', 'NVDA']. Duplicates and malformed entries are dropped."""
    out = []
    for tok in re.split(r"[\s,;]+", raw or ""):
        t = tok.strip().upper()
        if t and _TICKER.match(t) and t not in out:
            out.append(t)
    return out


@dataclass
class Settings:
    watchlist: list[str]
    lang: str = "en"
    horizon_days: float = 7.0
    sec_contact: str = ""
    n_boot: int = 20
    channels: dict = field(default_factory=dict)
    llm: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        e = os.environ if env is None else env
        lang = (e.get("BRIEF_LANG") or "en").strip().lower()
        try:
            horizon = float(e.get("HORIZON_DAYS") or 7)
        except ValueError:
            horizon = 7.0
        channels = {
            "telegram": {"token": e.get("TELEGRAM_BOT_TOKEN", ""), "chat_id": e.get("TELEGRAM_CHAT_ID", "")},
            "discord": {"url": e.get("DISCORD_WEBHOOK_URL", "")},
            "slack": {"url": e.get("SLACK_WEBHOOK_URL", "")},
            "email": {"sender": e.get("EMAIL_SENDER", ""), "password": e.get("EMAIL_PASSWORD", ""),
                      "to": e.get("EMAIL_TO", "") or e.get("EMAIL_SENDER", ""),
                      "host": e.get("EMAIL_SMTP_HOST", "smtp.gmail.com"),
                      "port": int(e.get("EMAIL_SMTP_PORT") or 465)},
        }
        llm = {"key": e.get("LLM_API_KEY", ""), "base_url": (e.get("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/"),
               "model": e.get("LLM_MODEL", "")}
        return cls(watchlist=parse_watchlist(e.get("WATCHLIST") or DEFAULT_WATCHLIST),
                   lang="ko" if lang.startswith("ko") else "en",
                   horizon_days=min(max(horizon, 1.0), 60.0),
                   sec_contact=(e.get("SEC_CONTACT_EMAIL") or "").strip(),
                   n_boot=int(e.get("N_BOOT") or 20), channels=channels, llm=llm)

    def active_channels(self) -> list[str]:
        c = self.channels
        on = []
        if c["telegram"]["token"] and c["telegram"]["chat_id"]:
            on.append("telegram")
        if c["discord"]["url"]:
            on.append("discord")
        if c["slack"]["url"]:
            on.append("slack")
        if c["email"]["sender"] and c["email"]["password"]:
            on.append("email")
        return on

    def llm_enabled(self) -> bool:
        return bool(self.llm["key"] and self.llm["model"])
