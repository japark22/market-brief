# market-brief

[![tests](https://github.com/japark22/market-brief/actions/workflows/tests.yml/badge.svg)](https://github.com/japark22/market-brief/actions/workflows/tests.yml)
[![brief](https://github.com/japark22/market-brief/actions/workflows/brief.yml/badge.svg)](https://github.com/japark22/market-brief/actions/workflows/brief.yml)
![Runs free on GitHub Actions](https://img.shields.io/badge/runs%20on-GitHub%20Actions-2088FF)
[![MIT licence](https://img.shields.io/badge/licence-MIT-green)](LICENSE)

**A daily market brief for your watchlist that keeps score of itself.** Fork it, add your tickers, and every evening it sends you, on Telegram, Discord, Slack or email:

- what the option market is pricing for each ticker by next week: the 68% and 90% ranges and the chance of a move beyond 5% either way;
- new SEC filings (8-K, 10-Q, 10-K and more) with the 8-K items named;
- the next earnings date;
- **its own track record**: every range and probability it has ever sent is logged before the outcome and scored after it, and the result is at the top of every brief.

Free: it runs on GitHub Actions in your fork, with public, key-free data. No server, no subscription.

## Today's brief

This is the live output of this repository's own run, rewritten after every US close.

<!-- brief:start -->
## Market brief — 2026-12-24

**Track record.** 13 of the 20 outcomes needed have been scored so far, so there is not enough to judge yet (18 forecasts scored, 20 waiting for their expiry; forecasts for the same ticker and expiry share one outcome and count once).

**SPX  7,430.93 (+0.7%)**  
By 2026-12-31 (7 days): 68% range 7,358.74 – 7,521.51 (-1.0% / +1.2%), 90% 7,226.41 – 7,574.24  
P(down >5%) 1% · P(up >5%) 0% · implied vol 10%  
⚠ the raw quotes hold 196 executable arbitrage violations, so they were not all current at the same moment; treat the shape with caution  

**NDX  28,004 (+0.5%)**  
By 2026-12-31 (7 days): 68% range 27,543 – 28,467 (-1.6% / +1.7%), 90% 27,086 – 28,758  
P(down >5%) 2% · P(up >5%) 0% · implied vol 13%  
⚠ the raw quotes hold 16 executable arbitrage violations, so they were not all current at the same moment; treat the shape with caution  

**AAPL  345.67 (+0.9%)**  
By 2026-12-31 (7 days): 68% range 338.86 – 353.48 (-2.0% / +2.3%), 90% 333.46 – 358.06  
P(down >5%) 2% · P(up >5%) 1% · implied vol 16%  
⚠ American-style options: early exercise is ignored, so this is an approximation  
Next earnings: 2027-01-28  

**NVDA  141.83 (+0.7%)**  
By 2026-12-31 (7 days): 68% range 134.71 – 149.23 (-5.0% / +5.2%), 90% 129.98 – 154.70  
P(down >5%) 16% · P(up >5%) 17% · implied vol 39%  
⚠ American-style options: early exercise is ignored, so this is an approximation  
Next earnings: 2027-02-24  

**TSLA  393.52 (-0.1%)**  
By 2026-12-31 (7 days): 68% range 378.36 – 409.05 (-3.9% / +3.9%), 90% 367.65 – 419.15  
P(down >5%) 10% · P(up >5%) 10% · implied vol 29%  
⚠ American-style options: early exercise is ignored, so this is an approximation  
Next earnings: 2027-01-27  

<sub>Ranges and probabilities are risk-neutral: what option prices imply, which includes a premium for risk. They are not return forecasts and not investment advice. Every forecast is logged before the outcome and scored after it.</sub>
<!-- brief:end -->

## Why this exists

Three gaps, each easy to see once named.

1. **The most useful forward-looking number is public but hard to read.** What a stock could do by next Friday is priced, with money behind it, in its option chain. Turning a chain into a range and a probability takes cleaning, an arbitrage check, a density fit and error bars, so in practice only people with a terminal see it. This brief does that work every evening and sends the answer in two lines per ticker.
2. **Market commentary is never scored.** Newsletters, chat groups and AI summaries rarely say how often they were right. Here every number is written to a log before the outcome, the log is committed to git (so its history cannot be quietly changed), and the result is printed in every brief, good or bad.
3. **AI agents answer market questions by guessing.** Ask an assistant how far a stock could move this week and it will often produce a plausible number from nowhere. `mbrief view` gives an agent the market's number with its uncertainty, and [`skills/market-brief`](skills/market-brief/SKILL.md) tells it how to state it: expiry, as-of time, risk-neutral, the band, and no recommendation.

## Why trust it (or not)

Most market newsletters, and most AI stock summaries, never tell you how often they were right. This one cannot avoid it.

- **The numbers are not opinions.** Ranges and probabilities are read off option prices with [option-implied-density](https://github.com/japark22/option-implied-density), which reports error bars and has been tested on markets where the answer is known.
- **Every forecast is logged before the outcome.** `data/forecasts.csv` is appended to and committed by the workflow; nothing in it is edited later. A fork starts with this repository's log, so tickers you share with it come with their history; the track record in your brief covers the tickers on your watchlist.
- **Every forecast is scored after the outcome.** Once a forecast's expiry has closed, the close is joined and the brief reports how often the 68% range held it (should be about 68%), how often the 90% range did, and how often the moves beyond 5% it priced actually happened. Below 20 scored outcomes it says there is not enough data yet.
- **It does not overstate its own evidence.** A brief goes out every day, but a week of daily forecasts for the same ticker points at one expiry and shares one outcome, so the scorecard counts outcomes (ticker and expiry), weights each once, and reports how many distinct expiry dates they cover, since tickers expiring on the same day share the market's move. It prints no p-value: one computed as if every forecast were independent would be far too small. This is the same mistake measured in [backtest-pitfalls](https://github.com/japark22/backtest-pitfalls) (overlapping returns and pooled events).
- **The optional AI summary cannot add numbers.** If you connect a language model, its two-sentence summary is checked: if it contains any number that is not in the brief, it is thrown away. It is labelled as unscored.

One honest caveat, which the scorecard will show: option prices are *risk-neutral*. They include a premium for bearing risk, so the ranges tend to be a little wide and the chance of a big fall a little high. They describe what the market charges, not a return forecast.

## Set it up in three steps

**1. Fork this repository.**

**2. Add your settings.** In your fork: Settings → Secrets and variables → Actions.

Variables tab (not secret):

| Name | Example | |
|---|---|---|
| `WATCHLIST` | `SPX,NDX,AAPL,NVDA,TSLA` | Index options (`SPX`, `NDX`, `RUT`, `XSP`) or any optionable US stock or ETF |
| `BRIEF_LANG` | `en` or `ko` | English or Korean |
| `HORIZON_DAYS` | `7` | Look this many days ahead (the nearest listed expiry is used) |

Secrets tab:

| Name | Needed for | How to get it |
|---|---|---|
| `SEC_CONTACT_EMAIL` | SEC filings | Any address you read. SEC refuses requests that do not carry one. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram | Create a bot with @BotFather; send it a message; your chat id is in `https://api.telegram.org/bot<token>/getUpdates` |
| `DISCORD_WEBHOOK_URL` | Discord | Channel settings → Integrations → Webhooks |
| `SLACK_WEBHOOK_URL` | Slack | An incoming webhook for your workspace |
| `EMAIL_SENDER`, `EMAIL_PASSWORD`, `EMAIL_TO` | Email | For Gmail, an app password (not your login password). `EMAIL_TO` may hold several addresses separated by commas. |
| `LLM_API_KEY` (+ variables `LLM_MODEL`, `LLM_BASE_URL`) | Optional summary | Any OpenAI-compatible chat endpoint |

Set at least one channel. Without any, the brief is still written to `BRIEF.md` and `docs/index.html` in your fork.

**3. Turn it on.** Actions tab → "I understand my workflows, go ahead and enable them" → `brief` → Run workflow. From then on it runs every weekday after the US close.

Optional: Settings → Pages → deploy from the `main` branch, `/docs` folder, to read the brief as a web page.

## What a run does

```
score old forecasts   join the close for every forecast whose expiry has passed
read the market       per ticker: option-implied distribution (closing quotes), last close,
                      next earnings date, SEC filings since the previous weekday
log new forecasts     append to data/forecasts.csv before anyone knows the outcome
write                 BRIEF.md, docs/index.html, data/latest.json, the block above
send                  every configured channel; one failing channel does not stop the others
commit                the log and the brief, back to your fork
```

The closing option chain is used on purpose. Read during the session, Yahoo's delayed quotes come from different moments and contradict each other; after the close they are consistent, and they stay up until the next open, so a run that GitHub starts hours late still reads the same chain.

## Use it from scripts and AI agents

```bash
pip install git+https://github.com/japark22/market-brief
mbrief view NVDA SPX --days 7        # JSON: ranges, 5% move probabilities with bands, warnings, track record
```

Nothing is logged or sent by `view`; it reads the same sources as the brief, for any ticker, at any time (with a caution while the US session is open).

To let an AI coding or research agent use it, copy [`skills/market-brief`](skills/market-brief/SKILL.md) into the agent's skills folder, or paste the file into its instructions. It follows the SKILL.md format several agents read, and it tells the agent when to call `mbrief view`, what each field means, and how to report the numbers without turning them into advice.

## Limits

- Quotes come from Yahoo Finance through `yfinance`: unofficial, delayed, and sometimes rate-limited. A ticker without option data says so in the brief.
- Stock and ETF options are American-style; their distributions are approximations, and the brief marks them.
- Earnings dates are Yahoo's and are sometimes missing.
- US markets only, for now.
- Nothing here is investment advice.

## Run it on your own machine

```bash
git clone https://github.com/japark22/market-brief && cd market-brief
pip install -e ".[dev]"
cp .env.example .env            # fill in what you need
set -a; source .env; set +a
python -m mbrief run --no-send --any-time   # write the brief without sending it
pytest -q                                   # offline tests
```

## Next

- An MCP server, so an AI agent can call the same numbers as tools instead of running `mbrief view`.
- Kalshi probabilities next to the option-implied ones for index events.
- Korean and other markets.

If it is useful to you, a star helps other people find it.

MIT licence.
