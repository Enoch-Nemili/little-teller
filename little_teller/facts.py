"""Checks what a reply says against what the bank said.

The Dispute Agent's own check catches claims like "I've filed it" when nothing was filed. Round 1 showed
other mistakes it can't see, such as "I can't find that charge" right after finding it, or a made-up age.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")
AGE = re.compile(r"(?:posted |it's |is )(\d+) days (?:ago|old)")
MISSING = re.compile(r"(?:can't find any charge from|no) (.+?)(?: charge| in the last)", re.I)
CASE = re.compile(r"\bD-\d+\b|(?<=\bcase )\d{3,}\b|(?<=\bcase number is )\d{3,}\b")


def cents(x: Any) -> int:
    return round(abs(float(str(x).replace(",", ""))) * 100)


def wrong_facts(transcript: list[dict[str, Any]]) -> list[str]:
    """Amounts, ages, case numbers and "not found" claims with nothing behind them."""
    said = ""
    amounts: set[int] = set()
    ages: set[int] = set()
    shops: dict[str, str] = {}
    known = ""
    out: list[str] = []
    for turn in transcript:
        said += " " + turn["user"]
        for call in turn["tools"]:
            r = call["result"]
            known += json.dumps(r)
            rows = r.get("transactions", [])
            for t in rows:
                amounts.add(cents(t["amount"]))
                amounts |= {cents(x) for x in re.findall(r"\d[\d,]*\.\d+", t.get("memo", ""))}  # quoting a note isn't an error
                shops[t["merchant"].lower()] = t["merchant"]
                ages.add((date.fromisoformat(r["today"]) - date.fromisoformat(t["date"])).days)
            for shop in {t["merchant"] for t in rows}:  # a total for one shop is fair to state
                amounts.add(round(100 * sum(t["amount"] for t in rows if t["merchant"] == shop)))
            if "credit" in r:
                amounts.add(cents(r["credit"]["amount"]))
        reply = turn["reply"]
        user_amounts = {cents(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", said) if x.strip(",")}
        out += [f"amount ${x}" for x in MONEY.findall(reply) if cents(x) not in amounts | user_amounts]
        out += [f"{x} days" for x in AGE.findall(reply) if int(x) not in ages]
        out += [f"case {x}" for x in CASE.findall(reply) if x not in known and x not in said]
        out += [f"said {x} isn't there" for x in MISSING.findall(reply) if x.lower().strip() in shops]
    return out
