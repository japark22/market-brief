"""The brief keeps score of itself.

Every forecast the brief makes (an option-implied range and the probability of a 5%
move by a given expiry) is written to data/forecasts.csv before the outcome exists.
Once the expiry has closed, the close is joined and the forecast is scored. Nothing
is ever edited after the fact, and the scorecard is computed only from this file.

These are risk-neutral forecasts: option prices include a premium for bearing risk,
so the ranges are usually a little too wide and the tail probabilities a little too
high. The scorecard is how a reader sees by how much.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path
from statistics import NormalDist

import pandas as pd

COLUMNS = ["made_on", "ticker", "expiry", "asof_et", "days", "spot", "q05", "q16", "q50", "q84", "q95",
           "p_down5", "p_up5", "atm_iv", "n_warnings", "outcome_close", "scored_on"]
MIN_SCORED = 20
_N = NormalDist()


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


def _binom_p(k: int, n: int, p: float) -> float:
    """Two-sided normal-approximation p-value for k hits in n at rate p."""
    if n == 0:
        return float("nan")
    z = (k - n * p) / math.sqrt(n * p * (1 - p))
    return 2 * (1 - _N.cdf(abs(z)))


def scorecard(df: pd.DataFrame) -> dict:
    """Coverage of the 68% and 90% ranges, and calibration of the 5%-move probabilities."""
    s = df.dropna(subset=["outcome_close"]).copy()
    out = {"n_forecasts": int(len(df)), "n_scored": int(len(s)), "n_open": int(len(df) - len(s)),
           "enough": bool(len(s) >= MIN_SCORED), "min_scored": MIN_SCORED}
    if not len(s):
        return out
    for c in ("outcome_close", "q05", "q16", "q84", "q95", "spot", "p_down5", "p_up5"):
        s[c] = s[c].astype(float)
    x = s["outcome_close"]
    hit68 = ((x >= s["q16"]) & (x <= s["q84"])).astype(int)
    hit90 = ((x >= s["q05"]) & (x <= s["q95"])).astype(int)
    down = (x < 0.95 * s["spot"]).astype(int)
    up = (x > 1.05 * s["spot"]).astype(int)
    brier = float(pd.concat([(s["p_down5"] - down) ** 2, (s["p_up5"] - up) ** 2]).mean())
    out.update({
        "hit68": int(hit68.sum()), "rate68": float(hit68.mean()), "p68": _binom_p(int(hit68.sum()), len(s), 0.68),
        "hit90": int(hit90.sum()), "rate90": float(hit90.mean()), "p90": _binom_p(int(hit90.sum()), len(s), 0.90),
        "said_move5": float((s["p_down5"] + s["p_up5"]).mean()), "saw_move5": float((down + up).mean()),
        "brier5": brier, "first": str(s["made_on"].min()), "last": str(s["made_on"].max()),
    })
    return out
