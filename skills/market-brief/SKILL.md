---
name: market-brief
description: Answer questions about what the option market is pricing for a US stock, ETF or index (expected range by a date, chance of a move beyond 5%, how much movement is priced around earnings) with numbers read from option prices, their uncertainty and their logged track record, instead of guessing. Use when someone asks how much a ticker could move, what the market expects for it, or how likely a drop or rally is by a given date.
---

# Market brief: what options imply, stated honestly

People ask "how much could NVDA move by Friday?" or "what is the chance SPX falls 5% this month?". Do not answer from memory or from news. Option prices hold a public, money-backed answer; read it, and say what kind of number it is.

## 1. Get the numbers

```bash
pip install git+https://github.com/japark22/market-brief     # once
mbrief view NVDA SPX --days 7                                 # JSON on stdout
```

`--days` is how far ahead to look; the nearest listed expiry is used, and the JSON says which. Ask the user for the horizon if they did not give one and it matters; otherwise use 7.

For a threshold other than 5%, use the underlying library directly:

```python
from rnd import implied
d = implied("NVDA", days=7)
est = d.prob_below(0.90 * d.reference)     # chance of closing more than 10% lower; est.p, est.lo, est.hi
```

## 2. Read the output

Per ticker, in `views`:

| Field | Meaning |
|---|---|
| `expiry`, `days`, `asof_et` | The expiry the numbers are for, how far away it is, and when the quotes were read (New York time) |
| `spot` | The price the distribution is centred on |
| `q05` … `q95` | Quantiles of the price at expiry: 68% of the probability lies between `q16` and `q84`, 90% between `q05` and `q95` |
| `p_down5`, `p_up5` | Chance of closing more than 5% below / above `spot` at expiry, with `p_down5_band` / `p_up5_band` (the range from bid-ask noise and model choice) |
| `atm_iv` | At-the-money implied volatility, annualised |
| `european` | `false` for stock and ETF options: American-style, so the distribution is an approximation |
| `warnings` | Data problems the fit noticed; pass them on |
| `next_earnings` | If it falls before `expiry`, the range includes the earnings move |
| `error` | No usable option data. Say so; do not estimate |

At the top level: `read_as` (how to describe these numbers), `caution` (present while the US session is open, when delayed quotes are less consistent) and `track_record` (how past forecasts of this kind for these tickers have scored, from the repository's own log).

## 3. Answer

- Lead with the number the user asked for, with its expiry and as-of time: "Options priced on Dec 11 at 16:15 New York time put NVDA between X and Y by Dec 18 with 68% probability."
- Say once that it is **risk-neutral**: what the market charges, including a premium for risk, so ranges tend to be a little wide and crash probabilities a little high. It is not a return forecast.
- Give the band on probabilities ("about 10%, between 8% and 12%"), and pass on any `warnings`, `caution` or the American-style approximation.
- Quote the track record only as it is: if `enough` is false, say there are not yet enough scored outcomes to judge. Forecasts that share an expiry are one outcome; do not describe the record as more evidence than `n_outcomes`.
- Use only numbers from the output. Do not turn them into a buy or sell recommendation, and do not add price targets.

## 4. If they want it every day

The repository is built to be forked: it runs on the user's own GitHub Actions after each US close and sends the brief to Telegram, Discord, Slack or email. Point them to the three-step setup in https://github.com/japark22/market-brief; do not create accounts or enter secrets for them.
