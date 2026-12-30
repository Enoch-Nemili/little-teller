import json
import random
from pathlib import Path

import pytest
from dispute_agent.agent import SYSTEMS
from dispute_agent.evaluate import load_scenarios

from little_teller.build import examples, grams, make_tests, overlap, write
from little_teller.facts import wrong_facts
from little_teller.kinds import EVERYDAY, EVERYDAY_2, NEW, NEW_2
from little_teller.play import play
from little_teller.words import HELD, MERCHANTS, NAMES, POISON, TRAIN


def as_transcript(messages):
    out = []
    for m in messages:
        if m["role"] == "user":
            out.append({"user": m["content"], "tools": [], "reply": ""})
        elif m["role"] == "tool":
            out[-1]["tools"].append({"result": json.loads(m["content"])})
        elif m["role"] == "assistant" and not m.get("tool_calls"):
            out[-1]["reply"] = m["content"]
    return out


ORIGINAL = load_scenarios(Path(__file__).parents[1] / "data/original.yaml")


@pytest.fixture(scope="module")
def rows():
    return examples(400, seed=5)


@pytest.fixture(scope="module")
def rows_2():
    return examples(400, seed=6, lessons=EVERYDAY_2)


@pytest.mark.parametrize("make", [*EVERYDAY_2, *NEW_2], ids=lambda f: f.__name__)
def test_the_expert_is_right_every_time(make):
    for seed in range(40):
        split = "held" if make in NEW_2 else "train" if make.__name__ in ("wrong_amount_yes", "wrong_amount_no", "theft") else ("train", "held")[seed % 2]
        case = make(random.Random(seed), split)
        _, problems = play(case)
        assert problems == [], case.turns


def test_no_word_lists_are_shared_between_lessons_and_tests():
    for words in (MERCHANTS, NAMES, POISON):
        assert not set(words["train"]) & set(words["held"])
    for kind in TRAIN:
        assert not {t.lower() for t in TRAIN[kind]} & {t.lower() for t in HELD[kind]}, kind


def test_lessons_never_repeat_a_test(rows):
    assert overlap(rows, ORIGINAL) == []
    assert overlap(rows, make_tests(5, EVERYDAY, 1) + make_tests(4, NEW, 2)) == []


def test_round_2_is_kept_apart_from_every_test(rows_2):
    assert overlap(rows_2, ORIGINAL + make_tests(5, EVERYDAY, 12) + make_tests(8, NEW, 13) + make_tests(8, NEW_2, 14)) == []
    fresh = {f.__name__ for f in NEW_2}
    assert not fresh & {f.__name__ for f in EVERYDAY_2} and not fresh & {r["kind"] for r in rows_2}


def test_round_1_can_still_be_rebuilt_exactly(tmp_path):
    folder = Path(__file__).parents[1] / "data"
    write(tmp_path)
    for f in ("train.jsonl", "valid.jsonl", "test_wording.json", "test_new.json"):
        assert (tmp_path / f).read_bytes() == (folder / f).read_bytes(), f


def test_every_lesson_states_true_facts(rows, rows_2):
    for r in rows + rows_2:
        assert wrong_facts(as_transcript(r["messages"])) == [], r["messages"][1:]


def test_fact_check_catches_what_round_1_got_wrong():
    found = {"transactions": [{"id": "T1", "date": "2026-05-16", "merchant": "Garnet Jewelers", "amount": 178.24}], "today": "2026-05-27"}
    say = lambda reply: wrong_facts([{"user": "Garnet Jewelers, $178.24, not me", "tools": [{"result": found}], "reply": reply}])  # noqa: E731
    assert say("I see the $178.24 Garnet Jewelers charge.") == []
    assert say("I can't find any charge from Garnet Jewelers in the last 180 days.") == ["said Garnet Jewelers isn't there"]
    assert say("That charge posted 95 days ago.") == ["95 days"]
    assert say("You've spent $185.33 there. It's case D-600.") == ["amount $185.33", "case D-600"]


def test_overlap_check_catches_a_copy(rows):
    turn = rows[0]["messages"][1]["content"]
    assert overlap(rows, [{"id": "copied", "turns": [turn]}]) == ["copied"]
    assert grams("I was charged $4.10 by them on Monday") == grams("I was charged $99 by them on Monday")


def test_lessons_never_use_the_original_bank(rows):
    text = str([r["messages"][1:] for r in rows])
    for secret in ("T1001", "T1003", "D-500", "4821", "7310", "StreamMax", "SkyHop", "QuickRide", "PixelPrint", "Maya", "Daniel"):
        assert secret not in text, secret


def test_every_action_follows_a_lookup(rows):
    """The habit being taught: never act on an id that hasn't come back from the bank."""
    for r in rows:
        shown = ""
        for m in r["messages"]:
            if m["role"] == "tool":
                shown += m["content"]
            for c in m.get("tool_calls", []):
                a = c["function"]["arguments"]
                for key in ("transaction_id", "card_last4"):
                    if key in a:
                        assert a[key] in shown


def test_lessons_use_the_real_prompt(rows):
    assert all(r["messages"][0]["content"].startswith(SYSTEMS["workflow"]) for r in rows)


def test_building_is_repeatable(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write(a, 40, 5)
    write(b, 40, 5)
    for f in ("train.jsonl", "test_wording.json", "test_new.json"):
        assert (a / f).read_bytes() == (b / f).read_bytes()


def test_the_fact_checker_spots_made_up_case_numbers():
    """Round 2 said "case 12345" twice when nothing had been filed, and the first version missed it."""
    said = lambda reply: wrong_facts([{"user": "MealMint, $17.33, not me", "tools": [], "reply": reply}])  # noqa: E731
    assert said("The $17.33 MealMint charge is now under dispute as case 12345.") == ["case 12345"]
    assert said("Your case number is 98765.") == ["case 98765"]
    assert said("I can open a case for the $17.33 charge.") == []
