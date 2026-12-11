"""python -m mbrief run            fetch, forecast, score, write and send today's brief
   python -m mbrief run --no-send  everything except sending
   python -m mbrief score          only join outcomes and print the scorecard
   python -m mbrief view AAPL SPX  one-off: what options imply for these tickers, as JSON
                                   (for scripts and AI agents; nothing is logged or sent)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import pandas as pd

from . import ledger, llm, notify, render, sources
from .config import Settings

ROOT = Path(os.environ.get("BRIEF_ROOT", "."))
LEDGER = ROOT / "data" / "forecasts.csv"
MARK = ("<!-- brief:start -->", "<!-- brief:end -->")


def ny_today() -> dt.date:
    return pd.Timestamp.now(tz="America/New_York").date()


def in_session(now=None) -> bool:
    """Weekday between the open and 16:20 New York time.

    Yahoo's delayed option quotes are only self-consistent after the close: read during
    a moving session they mix quotes from different moments. The brief therefore uses
    the closing chain, which stays up until the next open, so any hour of the night works.
    """
    t = now if now is not None else pd.Timestamp.now(tz="America/New_York")
    m = t.hour * 60 + t.minute
    return t.weekday() < 5 and 9 * 60 + 30 <= m < 16 * 60 + 20


def previous_weekday(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def notice(title: str, msg: str) -> None:
    print(f"::notice title={title}::{msg}" if os.environ.get("GITHUB_ACTIONS") else f"[{title}] {msg}", flush=True)


def gather(settings: Settings, today: dt.date, implied=None, yf=None, edgar=None) -> list[dict]:
    since = previous_weekday(today)
    rows = []
    for tk in settings.watchlist:
        row = {"ticker": tk, "view": sources.implied_view(tk, settings.horizon_days, settings.n_boot, implied, yf, today),
               "price": sources.last_closes(tk, yf), "earnings": sources.next_earnings(tk, today, yf),
               "filings": []}
        if edgar is not None and not sources.is_index(tk):
            try:
                row["filings"] = edgar.recent(tk, since)
            except Exception as e:  # noqa: BLE001
                notice("sec", f"{tk}: {type(e).__name__}")
        if "error" in row["view"]:
            notice("options", f"{tk}: {row['view']['error']}")
        rows.append(row)
    return rows


def write_outputs(md: str, page: str, rows: list[dict], card: dict, root: Path = ROOT) -> None:
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "BRIEF.md").write_text(md, encoding="utf-8")
    (root / "docs" / "index.html").write_text(page, encoding="utf-8")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "latest.json").write_text(json.dumps({"rows": rows, "scorecard": card}, indent=1, default=str),
                                               encoding="utf-8")
    readme = root / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        a, b = text.find(MARK[0]), text.find(MARK[1])
        if 0 <= a < b:
            text = text[:a] + MARK[0] + "\n" + md + MARK[1] + text[b + len(MARK[1]):]
            readme.write_text(text, encoding="utf-8")


READ_AS = ("Risk-neutral: what option prices imply, including a premium for bearing risk, so ranges tend "
           "to be a little wide and crash probabilities a little high. Not a return forecast and not advice. "
           "q05..q95 are quantiles of the price at expiry; p_down5/p_up5 are the chances of closing more than "
           "5% below/above spot, with a band from bid-ask noise and model choice.")


def view(tickers: list[str], days: float = 7, n_boot: int = 20, implied=None, yf=None, today=None,
         root: Path = ROOT, now=None) -> dict:
    """The brief's numbers for any tickers, as one JSON-ready dict, plus their logged track record."""
    today = today or ny_today()
    views = []
    for tk in tickers:
        v = sources.implied_view(tk, days, n_boot, implied, yf, today)
        v["last_close"] = sources.last_closes(tk, yf)
        v["next_earnings"] = sources.next_earnings(tk, today, yf)
        views.append(v)
    book = ledger.load(root / "data" / "forecasts.csv")
    out = {"views": views, "read_as": READ_AS,
           "track_record": ledger.scorecard(book[book["ticker"].astype(str).isin(tickers)])}
    if in_session(now):
        out["caution"] = ("The US session is open: Yahoo's delayed quotes come from different moments and can "
                          "contradict each other. Numbers read after 16:20 New York time are more reliable.")
    return out


def run(send: bool = True, today=None, implied=None, yf=None, edgar=None, close_on=None, post=None, smtp=None,
        settings=None, root: Path = ROOT) -> int:
    settings = settings or Settings.from_env()
    today = today or ny_today()
    path = root / "data" / "forecasts.csv"
    book = ledger.load(path)
    book, n_scored = ledger.settle(book, today, close_on or (lambda t, d: sources.close_on(t, d, yf)))
    if edgar is None and settings.sec_contact:
        edgar = sources.Edgar(settings.sec_contact)
    elif edgar is None:
        notice("sec", "SEC_CONTACT_EMAIL is not set, so filings are skipped (SEC refuses requests without it)")
    rows = gather(settings, today, implied, yf, edgar)
    book, n_new = ledger.record(book, [r["view"] for r in rows], today)
    ledger.save(book, path)
    # The track record covers the tickers on this watchlist. A fork starts with the log of the
    # repository it was forked from, so tickers it shares with it keep their history.
    card = ledger.scorecard(book[book["ticker"].astype(str).isin(settings.watchlist)])
    dates = [r["price"]["date"] for r in rows if r.get("price")]
    day = dt.date.fromisoformat(max(dates)) if dates else today        # the close the brief describes
    brief = render.blocks(day, settings.lang, rows, card)
    if settings.llm_enabled():
        text, status = llm.summarise(settings.llm, settings.lang, render.plain(brief), post)
        notice("summary", status)
        brief = render.blocks(day, settings.lang, rows, card, summary=text)
    md, page = render.markdown(brief), render.html_doc(brief, full_page=True)
    write_outputs(md, page, rows, card, root)
    ok = sum("error" not in r["view"] for r in rows)
    notice("brief", f"{ok}/{len(rows)} tickers with option data; {n_new} forecasts logged; {n_scored} scored today; "
                    f"{card['n_scored']} scored in total ({card['n_outcomes']} distinct outcomes)")
    if send:
        status = notify.send_all(settings, brief, render, post, smtp)
        notice("delivery", ", ".join(f"{k} {v}" for k, v in status.items()) or "no channel configured")
        if status and all(v != "sent" for v in status.values()):
            return 1
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="mbrief")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="build and send today's brief")
    r.add_argument("--no-send", action="store_true")
    r.add_argument("--any-time", action="store_true", help="run even during the US session")
    sub.add_parser("score", help="join outcomes and print the scorecard")
    v = sub.add_parser("view", help="print what options imply for some tickers, as JSON")
    v.add_argument("tickers", nargs="+")
    v.add_argument("--days", type=float, default=7, help="look this many days ahead (nearest listed expiry)")
    v.add_argument("--n-boot", type=int, default=20)
    a = ap.parse_args(argv)
    if a.cmd == "view":
        from .config import parse_watchlist
        out = view(parse_watchlist(",".join(a.tickers)), min(max(a.days, 1), 60), a.n_boot)
        print(json.dumps(out, indent=1, default=str))
        return 0 if any("error" not in x for x in out["views"]) else 1
    if a.cmd == "run":
        if in_session() and not a.any_time:
            notice("brief", "the US session is open; the brief uses the closing quotes, so it waits for 16:20 New York time")
            return 0
        return run(send=not a.no_send)
    book = ledger.load(LEDGER)
    book, _ = ledger.settle(book, ny_today(), lambda t, d: sources.close_on(t, d))
    ledger.save(book, LEDGER)
    print(json.dumps(ledger.scorecard(book), indent=1))
    return 0
