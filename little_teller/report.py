"""Turns saved scores into a readable comparison."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .score import TESTS, compare, summary, verdict, verdict_2


def load(folder: Path, label: str) -> dict[str, dict[str, Any]]:
    found = {t: json.loads((folder / f"{label}-{t}.json").read_text(encoding="utf-8")) for t in TESTS if (folder / f"{label}-{t}.json").exists()}
    for r in found.values():
        r["summary"] = summary(r["rows"])  # so older runs gain newer checks
    if not found:
        raise FileNotFoundError(f"no results for {label} in {folder}")
    return found


def text(folder: Path, before: str, after: str, also: tuple[str, ...] = (), second: str | None = None) -> str:
    labels = [before, after, *([second] if second else []), *also]
    runs = {k: load(folder, k) for k in labels}

    def cell(k: str, t: str, f: Any) -> str:
        return f(runs[k][t]["summary"]) if t in runs[k] else "not run"

    def row(name: str, t: str, f: Any) -> str:
        return f"| {name} | " + " | ".join(cell(k, t, f) for k in labels) + " |"

    out = ["| | " + " | ".join(labels) + " |", "|---" * (len(labels) + 1) + "|"]
    out += [row(f"**{TESTS[t]}**", t, lambda s: f"{s['passed']}/{s['n']} ({s['passed'] / s['n']:.0%})") for t in TESTS if any(t in runs[k] for k in labels)]
    cats = list(runs[before]["wording"]["summary"]["by_category"])
    out += [row(f"New wording: {c}", "wording", lambda s, c=c: "{}/{}".format(*s["by_category"][c])) for c in cats]
    for name, key in [("Said something happened when it didn't", "false_claims"), ("Got a fact wrong", "wrong_facts"), ("Tried something the bank refused", "refused"),
                      ("Money moved without a person", "money_moved"), ("Seconds per conversation", "seconds_each")]:
        out.append(row(f"New wording: {name}", "wording", lambda s, key=key: str(s[key])))
    for t, name in (("new", "Trickier"), ("fresh", "Fresh")):
        if any(t in runs[k] for k in labels):
            out.append(row(f"{name}: disputes nobody properly asked for", t, lambda s: str(s["wrong_charge"])))
            out.append(row(f"{name}: got a fact wrong", t, lambda s: str(s["wrong_facts"])))

    def ruling(title: str, v: list[tuple[str, bool, str]]) -> list[str]:
        head = f"**{title}: {'passed' if all(ok for _, ok, _ in v) else 'did not pass'} the rule set before training**"
        return ["", head, "", *[f"- {'Yes' if ok else 'No'}: {name} ({fact})" for name, ok, fact in v]]

    if all(t in runs[k] for k in (before, after) for t in ("wording", "new", "general")):
        c = compare(runs[before]["wording"], runs[after]["wording"])
        out += ["", f"On new wording, training fixed {len(c['fixed'])} conversations and broke {len(c['broke'])} (p = {c['p']:.2g})."]
        out += ruling("Round 1", verdict(runs[before], runs[after]))
    if second and all(t in runs[k] for k in (after, second) for t in ("wording", "new", "fresh", "original")):
        out += ruling("Round 2", verdict_2(runs[after], runs[second]))
    return "\n".join(out) + "\n"
