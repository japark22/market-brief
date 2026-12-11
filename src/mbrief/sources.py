"""Everything the brief reads from outside. Each function takes its client as an argument,
so tests can pass a stand-in and nothing here needs the network to be tested.

Sources, all public and key-free:
  option chains and prices   Yahoo Finance through yfinance (unofficial, delayed)
  filings                    SEC EDGAR submissions API (needs a contact address in the User-Agent)
"""
from __future__ import annotations

import datetime as dt
import time
from typing import Callable, Optional

import pandas as pd

INDEXES = {"SPX", "NDX", "RUT", "XSP"}
FORMS = {"8-K", "10-Q", "10-K", "6-K", "20-F", "S-1", "DEF 14A"}
ITEMS = {
    "1.01": "material agreement", "1.02": "agreement ended", "1.03": "bankruptcy",
    "2.01": "acquisition or disposal", "2.02": "results", "2.03": "new debt", "2.05": "restructuring costs",
    "2.06": "impairment", "3.01": "listing notice", "4.01": "auditor change", "4.02": "restatement",
    "5.01": "change in control", "5.02": "officer or director change", "5.03": "bylaws amended",
    "5.07": "shareholder vote", "7.01": "Regulation FD", "8.01": "other events",
}
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{acc}-index.htm"


def is_index(ticker: str) -> bool:
    return ticker.lstrip("^") in INDEXES


def yahoo_symbol(ticker: str) -> str:
    return "^" + ticker.lstrip("^") if is_index(ticker) else ticker


# ------------------------------------------------------------------ options
def implied_view(ticker: str, horizon_days: float, n_boot: int = 20, implied: Optional[Callable] = None,
                 yf=None, today: Optional[dt.date] = None) -> dict:
    """The option-implied distribution at the listed expiry closest to `horizon_days` ahead.

    If that expiry cannot be fitted (a thin or inconsistent chain on one date), the two
    listed expiries next to it are tried, nearest first, and the brief says which one it
    used and why. The forecast is logged with the expiry it is actually for.
    """
    if implied is None:
        from rnd import implied
    try:
        return _view(implied(ticker, days=horizon_days, n_boot=n_boot, n_jobs=2), ticker)
    except Exception as e:  # noqa: BLE001 - one ticker failing must not stop the brief
        first = f"{type(e).__name__}: {str(e)[:160]}"
    today = today or dt.date.today()
    for alt in _neighbour_expiries(ticker, horizon_days, today, yf):
        try:
            v = _view(implied(ticker, expiry=alt, days=horizon_days, n_boot=n_boot, n_jobs=2), ticker)
        except Exception:  # noqa: BLE001
            continue
        v["warnings"].insert(0, f"the expiry nearest {horizon_days:g} days could not be fitted ({first}), "
                                f"so this is the next listed one")
        return v
    return {"ticker": ticker, "error": first}


def _neighbour_expiries(ticker: str, horizon_days: float, today: dt.date, yf=None) -> list[dt.date]:
    """The listed expiries on either side of the one nearest the horizon, nearest first."""
    if yf is None:
        import yfinance as yf
    try:
        listed = sorted({pd.Timestamp(e).date() for e in yf.Ticker(yahoo_symbol(ticker)).options})
    except Exception:  # noqa: BLE001
        return []
    listed = [e for e in listed if e > today]
    if len(listed) < 2:
        return []
    target = today + dt.timedelta(days=horizon_days)
    i = min(range(len(listed)), key=lambda j: (abs((listed[j] - target).days), listed[j]))
    side = [listed[j] for j in (i - 1, i + 1) if 0 <= j < len(listed)]
    return sorted(side, key=lambda e: (abs((e - target).days), e))


def _view(d, ticker: str) -> dict:
    ref = float(d.reference)
    q = [float(v) for v in d.quantile([0.05, 0.16, 0.5, 0.84, 0.95])]
    down, up = d.prob_below(0.95 * ref), d.prob_above(1.05 * ref)
    return {
        "ticker": ticker, "name": d.name, "root": d.root, "expiry": d.expiry.strftime("%Y-%m-%d"),
        "days": round(float(d.days), 2), "asof_et": d.asof.strftime("%Y-%m-%d %H:%M"), "spot": ref,
        "q05": q[0], "q16": q[1], "q50": q[2], "q84": q[3], "q95": q[4],
        "p_down5": float(down.p), "p_up5": float(up.p),
        "p_down5_band": [float(down.lo), float(down.hi)], "p_up5_band": [float(up.lo), float(up.hi)],
        "atm_iv": float(d.summary()["atm_iv"]),
        "warnings": list(d.warnings), "european": bool(d.european),
    }


# ------------------------------------------------------------------ prices
def last_closes(ticker: str, yf=None) -> dict:
    """Last two daily closes: {'date', 'close', 'change'}; {} if unavailable."""
    if yf is None:
        import yfinance as yf
    try:
        h = yf.Ticker(yahoo_symbol(ticker)).history(period="10d", auto_adjust=False)
    except Exception:  # noqa: BLE001
        return {}
    if h is None or len(h) < 2 or "Close" not in h:
        return {}
    c = h["Close"].dropna()
    if len(c) < 2:
        return {}
    return {"date": pd.Timestamp(c.index[-1]).strftime("%Y-%m-%d"), "close": float(c.iloc[-1]),
            "change": float(c.iloc[-1] / c.iloc[-2] - 1.0)}


def close_on(ticker: str, day: str, yf=None) -> Optional[float]:
    """The official daily close on `day` (YYYY-MM-DD), or None if there is none yet."""
    if yf is None:
        import yfinance as yf
    start = pd.Timestamp(day)
    try:
        h = yf.Ticker(yahoo_symbol(ticker)).history(start=start.strftime("%Y-%m-%d"),
                                                    end=(start + pd.Timedelta(days=4)).strftime("%Y-%m-%d"),
                                                    auto_adjust=False)
    except Exception:  # noqa: BLE001
        return None
    if h is None or not len(h):
        return None
    idx = pd.to_datetime(h.index)
    idx = idx.tz_localize(None) if idx.tz is not None else idx
    hit = h["Close"][idx.normalize() == start.normalize()].dropna()
    return float(hit.iloc[0]) if len(hit) else None


def next_earnings(ticker: str, today: dt.date, yf=None) -> Optional[str]:
    """Next scheduled earnings date (best effort; Yahoo's calendar is not always filled in)."""
    if is_index(ticker):
        return None
    if yf is None:
        import yfinance as yf
    try:
        cal = yf.Ticker(ticker).calendar
    except Exception:  # noqa: BLE001
        return None
    dates = (cal or {}).get("Earnings Date") if isinstance(cal, dict) else None
    future = sorted(pd.Timestamp(x).date() for x in (dates or []) if pd.Timestamp(x).date() >= today)
    return future[0].isoformat() if future else None


# ------------------------------------------------------------------ SEC EDGAR
class Edgar:
    """Minimal EDGAR client: CIK lookup and recent filings, throttled and identified."""

    def __init__(self, contact: str, get: Optional[Callable] = None, min_interval: float = 0.25):
        self.ua = {"User-Agent": f"market-brief/0.1 ({contact})"}
        self._get = get
        self.min_interval = min_interval
        self._last = 0.0
        self._ciks: Optional[dict] = None

    def _json(self, url: str):
        if self._get is not None:
            return self._get(url, self.ua)
        import requests
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(3):
            self._last = time.monotonic()
            r = requests.get(url, headers=self.ua, timeout=20)
            if r.status_code in (429, 503):
                time.sleep(2 ** (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"SEC kept refusing {url}")

    def cik(self, ticker: str) -> Optional[int]:
        if self._ciks is None:
            data = self._json(SEC_TICKERS)
            self._ciks = {str(v["ticker"]).upper(): int(v["cik_str"]) for v in data.values()}
        return self._ciks.get(ticker.upper().replace(".", "-"))

    def recent(self, ticker: str, since: dt.date) -> list[dict]:
        """Filings of the forms in FORMS filed on or after `since`, newest first."""
        cik = self.cik(ticker)
        if cik is None:
            return []
        rec = (self._json(SEC_SUBMISSIONS.format(cik=cik)).get("filings") or {}).get("recent") or {}
        out = []
        for i, form in enumerate(rec.get("form", [])):
            if form not in FORMS or rec["filingDate"][i] < since.isoformat():
                continue
            acc = rec["accessionNumber"][i]
            items = [s.strip() for s in (rec.get("items", [""] * (i + 1))[i] or "").split(",") if s.strip()]
            out.append({"form": form, "date": rec["filingDate"][i],
                        "accepted_utc": rec.get("acceptanceDateTime", [""] * (i + 1))[i],
                        "items": [f"{x} {ITEMS[x]}" if x in ITEMS else x for x in items if x != "9.01"],
                        "url": SEC_INDEX.format(cik=cik, acc_nodash=acc.replace("-", ""), acc=acc)})
        return out
