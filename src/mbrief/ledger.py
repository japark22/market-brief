"""The brief keeps score of itself.

Every forecast the brief makes (an option-implied range and the probability of a 5%
move by a given expiry) is written to data/forecasts.csv before the outcome exists.
Once the expiry has closed, the close is joined and the forecast is scored. Nothing
is ever edited after the fact, and the scorecard is computed only from this file.

These are risk-neutral forecasts: option prices include a premium for bearing risk,
so the ranges are usually a little too wide and the tail probabilities a little too
high. The scorecard is how a reader sees by how much.

Forecasts are not independent. The brief makes one forecast a day, and every forecast
made during a week points at the same expiry, so five forecasts share one outcome. The
scorecard therefore counts outcomes, one per ticker and expiry, and weights each
outcome once however many forecasts pointed at it. Tickers that share an expiry date
also share the market's move on that date, so the real amount of evidence is smaller
still; the number of distinct expiry dates is reported for that reason. No p-value is
given, because one computed as if forecasts were independent would be far too small
(pitfalls 5 and 6 in https://github.com/japark22/backtest-pitfalls).
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

import pandas as pd

COLUMNS = ["made_on", "ticker", "expiry", "asof_et", "days", "spot", "q05", "q16", "q50", "q84", "q95",
           "p_down5", "p_up5", "atm_iv", "n_warnings", "outcome_close", "scored_on"]
MIN_OUTCOMES = 20


def load(path: Path) -> pd.DataFrame:
    if not Path(path).exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(path, dtype={"made_on": str, "expiry": str, "scored_on": str, "ticker": str})
    for c in COLUMNS:
        if c not in df:
            df[c] = pd.NA
    return df[COLUMNS]


def save(df: pd.DataFrame, path: Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    df[COLUMNS].to_csv(path, index=False, float_format="%.6g")


def record(df: pd.DataFrame, views: list[dict], made_on: dt.date) -> tuple[pd.DataFrame, int]:
    """Append one row per successful view; a ticker/expiry/as-of already on file is not added twice."""
    rows = []
    seen = set(zip(df["ticker"].astype(str), df["expiry"].astype(str), df["asof_et"].astype(str).str[:10]))
    for v in views:
        if "error" in v:
            continue
        key = (v["ticker"], v["expiry"], v["asof_et"][:10])
        if key in seen:
            continue
        seen.add(key)
        rows.append({**{c: v.get(c) for c in COLUMNS if c in v}, "made_on": made_on.isoformat(),
                     "n_warnings": len(v.get("warnings", [])), "outcome_close": pd.NA, "scored_on": pd.NA})
    if not rows:
        return df, 0
    new = pd.DataFrame(rows, columns=COLUMNS)
    return (pd.concat([df, new], ignore_index=True) if len(df) else new), len(rows)


def settle(df: pd.DataFrame, today: dt.date, close_on) -> tuple[pd.DataFrame, int]:
    """Join the close for every forecast whose expiry day is over. Returns (ledger, newly scored)."""
    df = df.copy()
    n = 0
    open_ = df["outcome_close"].isna() & (df["expiry"].astype(str) < today.isoformat())
    for (ticker, expiry), idx in df[open_].groupby(["ticker", "expiry"]).groups.items():
        c = close_on(ticker, expiry)
        if c is None or not math.isfinite(c):
            continue
        df.loc[idx, "outcome_close"] = float(c)
        df.loc[idx, "scored_on"] = today.isoformat()
        n += len(idx)
    return df, n


def scorecard(df: pd.DataFrame) -> dict:
    """Coverage of the 68% and 90% ranges and calibration of the 5%-move probabilities.

    Every rate is a mean over outcomes (ticker, expiry), each the mean of the forecasts
    that pointed at it, so a week of daily forecasts on one expiry counts once.
    """
    s = df.dropna(subset=["outcome_close"]).copy()
    s["outcome"] = s["ticker"].astype(str) + " " + s["expiry"].astype(str)
    n_out = int(s["outcome"].nunique())
    out = {"n_forecasts": int(len(df)), "n_scored": int(len(s)), "n_open": int(len(df) - len(s)),
           "n_outcomes": n_out, "n_expiries": int(s["expiry"].nunique()),
           "enough": bool(n_out >= MIN_OUTCOMES), "min_outcomes": MIN_OUTCOMES}
    if not len(s):
        return out
    for c in ("outcome_close", "q05", "q16", "q84", "q95", "spot", "p_down5", "p_up5"):
        s[c] = s[c].astype(float)
    x = s["outcome_close"]
    down = (x < 0.95 * s["spot"]).astype(float)
    up = (x > 1.05 * s["spot"]).astype(float)
    per = pd.DataFrame({
        "outcome": s["outcome"],
        "hit68": ((x >= s["q16"]) & (x <= s["q84"])).astype(float),
        "hit90": ((x >= s["q05"]) & (x <= s["q95"])).astype(float),
        "said": s["p_down5"] + s["p_up5"], "saw": down + up,
        "brier": ((s["p_down5"] - down) ** 2 + (s["p_up5"] - up) ** 2) / 2,
    }).groupby("outcome").mean().mean()
    out.update({
        "rate68": float(per["hit68"]), "rate90": float(per["hit90"]),
        "said_move5": float(per["said"]), "saw_move5": float(per["saw"]), "brier5": float(per["brier"]),
        "first": str(s["made_on"].min()), "last": str(s["made_on"].max()),
    })
    return out
