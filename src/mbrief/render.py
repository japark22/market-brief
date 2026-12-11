"""Turn the day's numbers into a brief: Markdown (GitHub, Discord), HTML (Telegram, email,
Pages) and plain text (Slack). The words come from fixed templates; every number comes
from the data passed in. An optional AI summary is shown separately and never scored.
"""
from __future__ import annotations

import datetime as dt
import html

T = {
    "en": {
        "title": "Market brief", "by": "By", "days": "days", "range68": "68% range", "range90": "90%",
        "down": "P(down >5%)", "up": "P(up >5%)", "iv": "implied vol", "earn": "Next earnings",
        "filings": "New SEC filings", "none_filings": "", "summary": "Summary (AI-written, not scored)",
        "record": "Track record", "error": "no option data today",
        "rec_few": "{n} of the {m} outcomes needed have been scored so far, so there is not enough to judge yet ({k} forecasts scored, {o} waiting for their expiry; forecasts for the same ticker and expiry share one outcome and count once).",
        "rec_ok": "{n} outcomes scored ({k} forecasts, {d} expiry dates, {f} to {l}; each ticker and expiry counts once). The 68% range held the close {r68:.0%} of the time (target 68%), the 90% range {r90:.0%} (target 90%). Moves beyond 5%: priced at {said:.0%} on average, happened {saw:.0%}.",
        "foot": "Ranges and probabilities are risk-neutral: what option prices imply, which includes a premium for risk. They are not return forecasts and not investment advice. Every forecast is logged before the outcome and scored after it.",
    },
    "ko": {
        "title": "마켓 브리핑", "by": "만기", "days": "일", "range68": "68% 범위", "range90": "90%",
        "down": "5% 넘게 하락할 확률", "up": "5% 넘게 상승할 확률", "iv": "내재변동성", "earn": "다음 실적 발표",
        "filings": "새 SEC 공시", "none_filings": "", "summary": "요약 (AI 작성, 채점 대상 아님)",
        "record": "적중 기록", "error": "오늘은 옵션 데이터 없음",
        "rec_few": "필요한 결과 {m}건 중 {n}건만 채점되어 아직 판단하기 이릅니다 (채점된 예측 {k}건, 만기를 기다리는 예측 {o}건. 같은 종목·같은 만기를 가리킨 예측은 결과 하나로 한 번만 셉니다).",
        "rec_ok": "채점된 결과 {n}건 (예측 {k}건, 만기일 {d}개, {f} ~ {l}. 종목·만기마다 한 번만 셈). 68% 범위 안에 종가가 들어온 비율 {r68:.0%} (목표 68%), 90% 범위 {r90:.0%} (목표 90%). 5% 넘는 움직임: 평균 {said:.0%}로 가격에 반영, 실제로는 {saw:.0%}.",
        "foot": "범위와 확률은 위험중립 기준입니다. 옵션 가격이 함의하는 값으로 위험 프리미엄이 포함되어 있으며, 수익률 예측이나 투자 조언이 아닙니다. 모든 예측은 결과가 나오기 전에 기록되고, 나온 뒤에 채점됩니다.",
    },
}


def _num(x: float) -> str:
    return f"{x:,.2f}" if abs(x) < 10_000 else f"{x:,.0f}"


def _pct(x: float) -> str:
    return f"{x:+.1%}"


def blocks(date: dt.date, lang: str, rows: list[dict], card: dict, summary: str = "") -> dict:
    """The brief as data: a header, one block per ticker, the track record and a footer."""
    t = T[lang]
    if card.get("enough"):
        rec = t["rec_ok"].format(n=card["n_outcomes"], k=card["n_scored"], d=card["n_expiries"], f=card["first"],
                                 l=card["last"], r68=card["rate68"], r90=card["rate90"], said=card["said_move5"],
                                 saw=card["saw_move5"])
    else:
        rec = t["rec_few"].format(n=card.get("n_outcomes", 0), m=card.get("min_outcomes", 20),
                                  k=card.get("n_scored", 0), o=card.get("n_open", 0))
    items = []
    for r in rows:
        v, px = r.get("view", {}), r.get("price", {})
        head = r["ticker"]
        if px:
            head += f"  {_num(px['close'])} ({_pct(px['change'])})"
        lines = []
        if "error" in v or not v:
            lines.append(t["error"])
        else:
            s = v["spot"]
            lines.append(f"{t['by']} {v['expiry']} ({v['days']:.0f} {t['days']}): {t['range68']} {_num(v['q16'])} – "
                         f"{_num(v['q84'])} ({_pct(v['q16'] / s - 1)} / {_pct(v['q84'] / s - 1)}), "
                         f"{t['range90']} {_num(v['q05'])} – {_num(v['q95'])}")
            lines.append(f"{t['down']} {v['p_down5']:.0%} · {t['up']} {v['p_up5']:.0%} · {t['iv']} {v['atm_iv']:.0%}")
            lines += [f"⚠ {w}" for w in v.get("warnings", [])]
        if r.get("earnings"):
            lines.append(f"{t['earn']}: {r['earnings']}")
        links = [(f"{f['form']} {f['date']}" + (f" ({', '.join(f['items'])})" if f["items"] else ""), f["url"])
                 for f in r.get("filings", [])]
        items.append({"head": head, "lines": lines, "links": links})
    return {"title": f"{t['title']} — {date.isoformat()}", "summary": summary, "summary_label": t["summary"],
            "record_label": t["record"], "record": rec, "items": items, "filings_label": t["filings"],
            "foot": t["foot"]}


def markdown(b: dict) -> str:
    L = [f"## {b['title']}", ""]
    if b["summary"]:
        L += [f"**{b['summary_label']}.** {b['summary']}", ""]
    L += [f"**{b['record_label']}.** {b['record']}", ""]
    for it in b["items"]:
        L.append(f"**{it['head']}**  ")
        L += [f"{x}  " for x in it["lines"]]
        if it["links"]:
            L.append(f"{b['filings_label']}: " + " · ".join(f"[{txt}]({url})" for txt, url in it["links"]) + "  ")
        L.append("")
    L.append(f"<sub>{b['foot']}</sub>")
    return "\n".join(L) + "\n"


def html_doc(b: dict, full_page: bool = False) -> str:
    e = html.escape
    P = [f"<b>{e(b['title'])}</b>", ""]
    if b["summary"]:
        P += [f"<b>{e(b['summary_label'])}.</b> {e(b['summary'])}", ""]
    P += [f"<b>{e(b['record_label'])}.</b> {e(b['record'])}", ""]
    for it in b["items"]:
        P.append(f"<b>{e(it['head'])}</b>")
        P += [e(x) for x in it["lines"]]
        if it["links"]:
            P.append(e(b["filings_label"]) + ": " + " · ".join(f'<a href="{e(url)}">{e(txt)}</a>' for txt, url in it["links"]))
        P.append("")
    P.append(f"<i>{e(b['foot'])}</i>")
    body = "\n".join(P)
    if not full_page:
        return body
    inner = body.replace("\n", "<br>\n")
    return ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
            "initial-scale=1'><title>" + e(b["title"]) + "</title><style>body{font:15px/1.5 system-ui,sans-serif;"
            "max-width:760px;margin:24px auto;padding:0 16px;color:#1b1b1b;background:#fcfcfb}a{color:#2a78d6}"
            "@media (prefers-color-scheme:dark){body{color:#e8e6e1;background:#161615}a{color:#7fb0ef}}</style>"
            "</head><body>" + inner + "</body></html>\n")


def plain(b: dict) -> str:
    L = [b["title"], ""]
    if b["summary"]:
        L += [f"{b['summary_label']}: {b['summary']}", ""]
    L += [f"{b['record_label']}: {b['record']}", ""]
    for it in b["items"]:
        L.append(it["head"])
        L += [f"  {x}" for x in it["lines"]]
        L += [f"  {b['filings_label']}: {txt} {url}" for txt, url in it["links"]]
        L.append("")
    L.append(b["foot"])
    return "\n".join(L)
