"""Offline tests: every outside service is replaced by a stand-in."""
import datetime as dt
import json
from collections import namedtuple
from types import SimpleNamespace

import pandas as pd
import pytest

from mbrief import cli, ledger, llm, notify, render, sources
from mbrief.config import Settings, parse_watchlist

Est = namedtuple("Est", "p lo hi")


class FakeImplied:
    """Stands in for rnd.implied: a fixed distribution around a spot price."""

    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []

    def __call__(self, ticker, days, n_boot, n_jobs, expiry=None):
        self.calls.append((ticker, expiry))
        if ticker in self.fail:
            raise ValueError("Yahoo returned no option contracts")
        spot = {"SPX": 7000.0}.get(ticker, 100.0)
        q = {0.05: 0.92, 0.16: 0.96, 0.5: 1.0, 0.84: 1.04, 0.95: 1.08}
        return SimpleNamespace(
            reference=spot, name=ticker, root=ticker, days=days,
            expiry=pd.Timestamp(f"{expiry or dt.date(2026, 12, 18)} 16:00"),
            asof=pd.Timestamp("2026-12-11 16:15"), warnings=[], european=ticker == "SPX",
            quantile=lambda ps: [spot * q[p] for p in ps], summary=lambda: {"atm_iv": 0.2},
            prob_below=lambda x: Est(0.10, 0.08, 0.12), prob_above=lambda x: Est(0.07, 0.05, 0.09))


class FakeYF:
    def __init__(self, cal=None):
        self.cal = cal or {}

    def Ticker(self, sym):
        idx = pd.to_datetime(["2026-12-10", "2026-12-11"])
        return SimpleNamespace(history=lambda **kw: pd.DataFrame({"Close": [100.0, 102.0]}, index=idx),
                               calendar=self.cal.get(sym, {}))


def edgar_get(url, headers):
    assert headers["User-Agent"].startswith("market-brief/0.1 (")
    if url.endswith("company_tickers.json"):
        return {"0": {"ticker": "AAPL", "cik_str": 320193}}
    return {"filings": {"recent": {
        "form": ["8-K", "4", "10-Q", "8-K"], "filingDate": ["2026-12-11", "2026-12-11", "2026-12-10", "2026-11-01"],
        "accessionNumber": ["0000320193-26-000101", "x", "0000320193-26-000100", "y"],
        "acceptanceDateTime": ["2026-12-11T21:05:00.000Z"] * 4, "items": ["5.02,9.01", "", "", "2.02"]}}}


def settings(**kw):
    env = {"WATCHLIST": "SPX, aapl;NVDA", "SEC_CONTACT_EMAIL": "me@example.com", **kw}
    return Settings.from_env(env)


def test_watchlist_and_settings():
    assert parse_watchlist("spx, aapl;;NVDA aapl BRK.B ^ndx bad$") == ["SPX", "AAPL", "NVDA", "BRK.B", "^NDX"]
    s = settings(BRIEF_LANG="Korean", HORIZON_DAYS="999", TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1")
    assert s.lang == "ko" and s.horizon_days == 60 and s.active_channels() == ["telegram"]
    assert not s.llm_enabled() and Settings.from_env({}).watchlist[0] == "SPX"


def test_edgar_keeps_recent_reports_and_names_the_items():
    got = sources.Edgar("me@example.com", get=edgar_get).recent("AAPL", dt.date(2026, 12, 10))
    assert [f["form"] for f in got] == ["8-K", "10-Q"]
    assert got[0]["items"] == ["5.02 officer or director change"]
    assert got[0]["url"].endswith("/320193/000032019326000101/0000320193-26-000101-index.htm")
    assert sources.Edgar("x", get=edgar_get).recent("ZZZZ", dt.date(2026, 1, 1)) == []


def test_ledger_logs_before_and_scores_after():
    book = ledger.load("does-not-exist.csv")
    views = [sources.implied_view(t, 7, 5, FakeImplied()) for t in ("SPX", "AAPL")]
    book, n = ledger.record(book, views + [{"ticker": "X", "error": "no data"}], dt.date(2026, 12, 11))
    assert n == 2 and book["outcome_close"].isna().all()
    book, n = ledger.record(book, views, dt.date(2026, 12, 11))
    assert n == 0                                                  # the same forecast is not logged twice
    asked = []

    def close_on(t, d):
        asked.append((t, d))
        return {"SPX": 7100.0, "AAPL": 109.0}[t]

    same, k = ledger.settle(book, dt.date(2026, 12, 18), close_on)
    assert k == 0 and asked == []                                  # not before the expiry day is over
    done, k = ledger.settle(book, dt.date(2026, 12, 19), close_on)
    assert k == 2 and sorted(asked) == [("AAPL", "2026-12-18"), ("SPX", "2026-12-18")]
    card = ledger.scorecard(done)
    assert card["n_scored"] == 2 and card["n_outcomes"] == 2 and card["n_expiries"] == 1 and not card["enough"]
    assert card["rate68"] == pytest.approx(0.5) and card["rate90"] == pytest.approx(0.5)  # SPX +1.4% in; AAPL +9% out
    assert card["saw_move5"] == pytest.approx(0.5)                 # AAPL rose more than 5%
    assert card["said_move5"] == pytest.approx(0.17)


def _scored(i, expiry, close):
    return dict(made_on=f"2026-0{1 + i // 28}-{1 + i % 28:02d}", ticker="SPX", expiry=expiry, asof_et="x", days=7,
                spot=100.0, q05=92, q16=96, q50=100, q84=104, q95=108, p_down5=0.1, p_up5=0.1, atm_iv=0.2,
                n_warnings=0, outcome_close=close, scored_on="2026-07-01")


def test_forecasts_sharing_an_outcome_count_once():
    # 25 daily forecasts that all point at one expiry are one outcome, not 25 pieces of evidence
    same = pd.DataFrame([_scored(i, "2026-06-30", 101.0) for i in range(25)], columns=ledger.COLUMNS)
    card = ledger.scorecard(same)
    assert card["n_scored"] == 25 and card["n_outcomes"] == 1 and not card["enough"]
    assert "p68" not in card                                       # no p-value computed as if independent

    # 24 forecasts on one expiry (all inside the range) and 1 on another (outside): each outcome weighs the same
    mixed = [_scored(i, "2026-06-30", 101.0) for i in range(24)] + [_scored(24, "2026-07-31", 120.0)]
    card = ledger.scorecard(pd.DataFrame(mixed, columns=ledger.COLUMNS))
    assert card["n_outcomes"] == 2 and card["rate68"] == pytest.approx(0.5)

    many = pd.DataFrame([_scored(i, f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", 100 + (i % 10) - 5)
                         for i in range(25)], columns=ledger.COLUMNS)
    card = ledger.scorecard(many)
    assert card["enough"] and card["n_outcomes"] == 25 and 0 < card["rate68"] <= 1


def test_view_returns_numbers_and_the_track_record(tmp_path):
    out = cli.view(["AAPL", "NVDA"], 7, 5, FakeImplied(fail={"NVDA"}), FakeYF(), dt.date(2026, 12, 11),
                   root=tmp_path, now=pd.Timestamp("2026-12-11 20:00", tz="America/New_York"))
    aapl, nvda = out["views"]
    assert aapl["q16"] == pytest.approx(96.0) and aapl["p_down5_band"] == [0.08, 0.12]
    assert aapl["last_close"]["date"] == "2026-12-11" and "error" in nvda
    assert out["track_record"]["n_outcomes"] == 0 and "Risk-neutral" in out["read_as"] and "caution" not in out
    json.dumps(out, default=str)
    during = cli.view(["AAPL"], 7, 5, FakeImplied(), FakeYF(), dt.date(2026, 12, 11), root=tmp_path,
                      now=pd.Timestamp("2026-12-11 11:00", tz="America/New_York"))
    assert "caution" in during


def test_render_in_both_languages_and_every_format():
    rows = [{"ticker": "AAPL", "view": sources.implied_view("AAPL", 7, 5, FakeImplied()),
             "price": {"date": "2026-12-11", "close": 102.0, "change": 0.02}, "earnings": "2027-01-29",
             "filings": sources.Edgar("x", get=edgar_get).recent("AAPL", dt.date(2026, 12, 10))},
            {"ticker": "NVDA", "view": {"ticker": "NVDA", "error": "x"}, "price": {}, "earnings": None, "filings": []}]
    card = {"n_scored": 3, "n_outcomes": 1, "min_outcomes": 20, "n_open": 4, "enough": False}
    for lang, word in (("en", "68% range 96.00 – 104.00"), ("ko", "68% 범위 96.00 – 104.00")):
        b = render.blocks(dt.date(2026, 12, 11), lang, rows, card)
        md, page, txt = render.markdown(b), render.html_doc(b, True), render.plain(b)
        assert word in md and "102.00 (+2.0%)" in md and "officer or director change" in md
        assert "<a href=\"https://www.sec.gov/" in page and "<!doctype html>" in page
        assert "3" in txt and "20" in txt
    assert "no option data today" in render.markdown(render.blocks(dt.date(2026, 12, 11), "en", rows, card))


def test_messages_are_split_under_the_limits():
    text = "\n\n".join(f"para {i} " + "x" * 300 for i in range(40))
    parts = notify.chunks(text, notify.DISCORD_LIMIT)
    assert len(parts) > 5 and all(len(p) <= notify.DISCORD_LIMIT for p in parts)
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")
    assert notify.chunks("x" * 5000, 1900)[0] == "x" * 1900


def test_ai_summary_may_not_add_numbers():
    src = "AAPL 102.00 (+2.0%). P(down >5%) 10% · P(up >5%) 7%."
    assert llm.grounded("Apple rose 2.0% to 102.00; a 5% fall is priced at 10%.", src)
    assert not llm.grounded("Apple could reach 120 next week.", src)

    class R:
        status_code = 200

        def __init__(self, text):
            self.text = text

        def json(self):
            return {"choices": [{"message": {"content": self.text}}]}

    cfg = {"key": "k", "base_url": "https://example.invalid/v1", "model": "m"}
    assert llm.summarise(cfg, "en", src, post=lambda *a, **k: R("Apple rose 2.0%."))[1] == "ok"
    assert llm.summarise(cfg, "en", src, post=lambda *a, **k: R("Target 150."))[0] == ""


def test_full_run_writes_logs_and_sends(tmp_path):
    (tmp_path / "README.md").write_text("intro\n<!-- brief:start -->\nold\n<!-- brief:end -->\nend\n")
    sent = []

    class Resp:
        status_code = 200

    def post(url, **kw):
        sent.append((url.split("/")[2], kw["json"]))
        return Resp()

    s = settings(DISCORD_WEBHOOK_URL="https://discord.example/webhook", TELEGRAM_BOT_TOKEN="secret-token",
                 TELEGRAM_CHAT_ID="42", SLACK_WEBHOOK_URL="https://slack.example/hook")
    implied = FakeImplied(fail={"NVDA"})
    code = cli.run(today=dt.date(2026, 12, 11), implied=implied, yf=FakeYF(),
                   edgar=sources.Edgar("x", get=edgar_get), close_on=lambda t, d: None, post=post,
                   settings=s, root=tmp_path)
    assert code == 0 and [t for t, _ in implied.calls] == ["SPX", "AAPL", "NVDA"]
    book = ledger.load(tmp_path / "data" / "forecasts.csv")
    assert list(book["ticker"]) == ["SPX", "AAPL"]
    readme = (tmp_path / "README.md").read_text()
    assert "old" not in readme and "Market brief — 2026-12-11" in readme and readme.endswith("end\n")
    ny = lambda x: pd.Timestamp(x, tz="America/New_York")  # noqa: E731
    assert cli.in_session(ny("2026-12-11 14:00")) and not cli.in_session(ny("2026-12-11 16:20"))
    assert not cli.in_session(ny("2026-12-12 14:00")) and not cli.in_session(ny("2026-12-11 07:00"))
    assert json.loads((tmp_path / "data" / "latest.json").read_text())["scorecard"]["n_forecasts"] == 2
    hosts = sorted({h for h, _ in sent})
    assert hosts == ["api.telegram.org", "discord.example", "slack.example"]
    tg = next(j for h, j in sent if h == "api.telegram.org")
    assert tg["parse_mode"] == "HTML" and tg["chat_id"] == "42"
    assert all("secret-token" not in json.dumps(j) for _, j in sent)


def test_a_day_with_no_option_data_fails_loudly(tmp_path):
    s = settings(WATCHLIST="NVDA")
    code = cli.run(send=False, today=dt.date(2026, 12, 11), implied=FakeImplied(fail={"NVDA"}), yf=FakeYF(),
                   edgar=None, close_on=lambda t, d: None, settings=Settings.from_env({"WATCHLIST": "NVDA"}),
                   root=tmp_path)
    assert code == 1 and s.watchlist == ["NVDA"]


def test_email_and_a_failing_channel():
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, password):
            sent["login"] = user

        def sendmail(self, frm, to, msg):
            sent["to"], sent["msg"] = to, msg

    class Bad:
        status_code = 500

    s = settings(EMAIL_SENDER="me@example.com", EMAIL_PASSWORD="app-password", EMAIL_TO="a@x.com, b@y.com",
                 DISCORD_WEBHOOK_URL="https://discord.example/webhook")
    b = render.blocks(dt.date(2026, 12, 11), "en", [], {"n_scored": 0, "n_outcomes": 0, "min_outcomes": 20, "n_open": 0})
    status = notify.send_all(s, b, render, post=lambda *a, **k: Bad(), smtp=FakeSMTP)
    assert status == {"discord": "failed: RuntimeError", "email": "sent"}
    assert sent["host"] == ("smtp.gmail.com", 465) and sent["to"] == ["a@x.com", "b@y.com"]
    import email
    msg = email.message_from_string(sent["msg"])
    assert "app-password" not in sent["msg"]
    assert str(email.header.make_header(email.header.decode_header(msg["Subject"]))).startswith("Market brief")


def test_track_record_text_once_there_is_enough():
    many = pd.DataFrame([_scored(i, f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", 100 + (i % 10) - 5)
                         for i in range(25)], columns=ledger.COLUMNS)
    card = ledger.scorecard(many)
    en = render.markdown(render.blocks(dt.date(2026, 12, 11), "en", [], card))
    ko = render.markdown(render.blocks(dt.date(2026, 12, 11), "ko", [], card))
    assert "25 outcomes scored (25 forecasts, 25 expiry dates" in en and "채점된 결과 25건" in ko


def test_an_expiry_that_cannot_be_fitted_falls_back_to_the_next_listed_one():
    class NearestFails(FakeImplied):
        def __call__(self, ticker, days, n_boot, n_jobs, expiry=None):
            if expiry is None:
                self.calls.append((ticker, None))
                raise RuntimeError("no smile fitter succeeded")
            return super().__call__(ticker, days, n_boot, n_jobs, expiry)

    yf = SimpleNamespace(Ticker=lambda sym: SimpleNamespace(
        options=("2026-12-11", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2027-01-15")))
    imp = NearestFails()
    v = sources.implied_view("SPX", 7, 5, imp, yf, dt.date(2026, 12, 11))
    assert v["expiry"] == "2026-12-17"                              # 12-18 failed; 12-17 is the nearer neighbour
    assert "could not be fitted (RuntimeError: no smile fitter succeeded)" in v["warnings"][0]
    assert imp.calls == [("SPX", None), ("SPX", dt.date(2026, 12, 17))]

    class AllFail(FakeImplied):
        def __call__(self, *a, **k):
            raise RuntimeError("no smile fitter succeeded")
    v = sources.implied_view("SPX", 7, 5, AllFail(), yf, dt.date(2026, 12, 11))
    assert v == {"ticker": "SPX", "error": "RuntimeError: no smile fitter succeeded"}
    # without a listing (Yahoo down) there is nothing to fall back to, and the first error is reported
    assert "error" in sources.implied_view("SPX", 7, 5, NearestFails(), SimpleNamespace(), dt.date(2026, 12, 11))
