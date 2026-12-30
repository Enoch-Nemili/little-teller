"""Makes the practice conversations and the two new tests, and proves the two don't overlap."""

from __future__ import annotations

import json
import random
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .kinds import EVERYDAY, EVERYDAY_2, NEW, NEW_2, Case
from .play import TOOLS, for_training, play

CATEGORY_ORDER = ["dispute", "ambiguous", "ineligible", "card", "security", "info", "new"]


def examples(n: int, seed: int, lessons: dict[Any, int] = EVERYDAY) -> list[dict[str, Any]]:
    """``n`` different, verified practice conversations."""
    rng = random.Random(seed)
    makers, weights = list(lessons), list(lessons.values())
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    while len(out) < n:
        case = rng.choices(makers, weights)[0](rng, "train")
        messages, problems = play(case)
        if problems:
            raise AssertionError(f"{case.kind}: {problems}\n{json.dumps(messages[1:], indent=1)}")
        key = json.dumps(messages[1:])
        if key not in seen:
            seen.add(key)
            out.append({"kind": case.kind, "messages": for_training(messages)})
    return out


def as_scenario(case: Case, i: int) -> dict[str, Any]:
    """The format the Dispute Agent's own evaluation reads, plus the made-up bank it runs on."""
    return {"id": f"{case.kind}-{i}", "category": case.category, "customer": case.world.mine,
            "turns": case.turns, "expect": case.expect, "bank": case.world.raw}


def make_tests(per_kind: int, makers: Iterable[Any], seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for make in makers:
        texts: set[str] = set()
        i = 0
        while i < per_kind:
            case = make(rng, "held")
            _, problems = play(case)
            if problems:
                raise AssertionError(f"the expert fails its own test, {case.kind}: {problems} {case.turns}")
            if " ".join(case.turns) in texts and len(texts) < per_kind // 2:
                continue
            texts.add(" ".join(case.turns))
            i += 1
            out.append(as_scenario(case, i))
    return sorted(out, key=lambda s: CATEGORY_ORDER.index(s["category"]))


def grams(text: str, n: int = 6) -> set[tuple[str, ...]]:
    """Runs of six words, with numbers blanked so only the wording counts."""
    words = re.sub(r"\$?\d[\d.,/]*", "#", text.lower())
    w = re.findall(r"[a-z#']+", words)
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def user_text(row: dict[str, Any]) -> list[str]:
    return [m["content"] for m in row["messages"] if m["role"] == "user"]


def overlap(train: list[dict[str, Any]], scenarios: list[dict[str, Any]]) -> list[str]:
    """Test ids whose wording also appears in practice: a whole turn, or any run of six words."""
    turns = {t.lower().strip(" .!?") for r in train for t in user_text(r)}
    runs: set[tuple[str, ...]] = set()
    for r in train:
        for t in user_text(r):
            runs |= grams(t)
    return [s["id"] for s in scenarios if any(t.lower().strip(" .!?") in turns or grams(t) & runs for t in s["turns"])]


def write(folder: Path, n_train: int = 700, n_valid: int = 60, seed: int = 11, round_: int = 1) -> dict[str, Any]:
    """Round 2 keeps both of round 1's tests as they were, and adds one of its own."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = examples(n_train + n_valid, seed if round_ == 1 else seed + 100, EVERYDAY if round_ == 1 else EVERYDAY_2)
    tests = {"wording": make_tests(5, EVERYDAY, seed + 1), "new": make_tests(8, NEW, seed + 2)}
    if round_ == 2:
        tests["fresh"] = make_tests(8, NEW_2, seed + 3)
    for name, part in (("train", rows[:n_train]), ("valid", rows[n_train:])):
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in part), encoding="utf-8")
    for name, items in tests.items():
        (folder / f"test_{name}.json").write_text(json.dumps(items, indent=1), encoding="utf-8")
    (folder / "tools.json").write_text(json.dumps(TOOLS, indent=1), encoding="utf-8")
    every = [s for items in tests.values() for s in items]
    return {"train": n_train, "valid": n_valid, **{f"test_{k}": len(v) for k, v in tests.items()},
            "kinds": dict(Counter(r["kind"] for r in rows)), "overlap": overlap(rows, every)}
