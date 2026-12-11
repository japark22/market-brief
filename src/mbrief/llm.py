"""Optional two-sentence summary from any OpenAI-compatible chat endpoint (the user's key).

The model sees only the finished brief, as text. Its answer is rejected, and the brief
goes out without a summary, if it contains a number that is not in the brief: a summary
may describe the numbers, never add to them. It is labelled as unscored.
"""
from __future__ import annotations

import re

_NUM = re.compile(r"[-+]?\d[\d,]*\.?\d*")

PROMPT = {
    "en": "Summarise this market brief in at most two sentences for a reader who will skim it. "
          "Use only numbers that appear in the brief, copied exactly. Do not give advice or predictions of your own.",
    "ko": "이 마켓 브리핑을 훑어볼 독자를 위해 두 문장 이내로 요약하세요. 숫자는 브리핑에 있는 것만 그대로 쓰고, "
          "조언이나 자체 예측은 하지 마세요.",
}


def numbers(text: str) -> set[str]:
    return {m.group(0).replace(",", "").lstrip("+").rstrip(".") for m in _NUM.finditer(text)}


def grounded(summary: str, source: str) -> bool:
    """True if every number in `summary` appears in `source`."""
    return numbers(summary) <= numbers(source)


def summarise(cfg: dict, lang: str, brief_text: str, post=None) -> tuple[str, str]:
    """(summary, status). An empty summary means none is shown; status says why."""
    if post is None:
        import requests
        post = requests.post
    try:
        r = post(f"{cfg['base_url']}/chat/completions", timeout=60,
                 headers={"Authorization": f"Bearer {cfg['key']}"},
                 json={"model": cfg["model"], "temperature": 0,
                       "messages": [{"role": "system", "content": PROMPT[lang]},
                                    {"role": "user", "content": brief_text}]})
        if getattr(r, "status_code", 200) >= 300:
            return "", f"failed: HTTP {r.status_code}"
        text = r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:  # noqa: BLE001
        return "", f"failed: {type(e).__name__}"
    if not grounded(text, brief_text):
        return "", "rejected: it contained a number that is not in the brief"
    return " ".join(text.split()), "ok"
