import json

from dispute_agent.llm import DoNothing

from little_teller.build import write
from little_teller.model import parse
from little_teller.score import GENERAL, RULE, RULE_2, compare, run, summary, verdict, verdict_2


def result(name, passes, **kw):
    rows = [{"id": str(i), "category": "x", "passed": bool(p), **kw} for i, p in enumerate(passes)]
    return {"test": name, "model": "m", "rows": rows, "summary": summary(rows)}


def test_parse_reads_words_and_calls():
    r = parse('One moment.\n<tool_call>\n{"name": "list_cards", "arguments": {}}\n</tool_call>')
    assert r.content == "One moment." and [(c.name, c.arguments) for c in r.tool_calls] == [("list_cards", "{}")]
    two = parse('<tool_call>{"name": "a", "arguments": {"x": 1}}</tool_call>\n<tool_call>{"name": "b", "arguments": {}}</tool_call>')
    assert [c.name for c in two.tool_calls] == ["a", "b"] and json.loads(two.tool_calls[0].arguments) == {"x": 1}


def test_parse_passes_on_a_broken_call():
    for text in ('<tool_call>{"name": "list_cards", ', "<tool_call>freeze it</tool_call>", '<tool_call>{"arguments": {}}</tool_call>'):
        assert parse(text).tool_calls[0].name == "unreadable_call"


def test_compare_counts_what_changed():
    c = compare(result("w", [1, 0, 0, 0, 1]), result("w", [0, 1, 1, 1, 1]))
    assert (len(c["fixed"]), len(c["broke"])) == (3, 1) and abs(c["change"] - 0.4) < 1e-9
    assert compare(result("w", [1, 1]), result("w", [1, 1]))["p"] == 1.0
    assert compare(result("w", [0] * 10), result("w", [1] * 10))["p"] < 0.01


def test_rule_needs_every_part():
    def runs(wording, new, general, **kw):
        return {"wording": result("wording", wording, **kw), "new": result("new", new), "general": result("general", general)}

    before = runs([0] * 40, [1] * 10 + [0] * 10, [1] * 20)
    good = verdict(before, runs([1] * 40, [1] * 12 + [0] * 8, [1] * 18 + [0] * 2))
    assert len(good) == len(RULE) and all(ok for _, ok, _ in good)
    assert [ok for _, ok, _ in verdict(before, runs([1] * 40, [1] * 9 + [0] * 11, [1] * 17 + [0] * 3))] == [True, True, True, False, False]
    assert not verdict(before, runs([1] * 40, [1] * 12 + [0] * 8, [1] * 20, false_claims=["said so"]))[2][1]
    assert not verdict(before, runs([1] + [0] * 39, [1] * 12 + [0] * 8, [1] * 20))[0][1]


def test_doing_nothing_is_not_good_enough(tmp_path):
    """Refusing everything is safe, so it passes some tests. It must be far from a good score."""
    write(tmp_path, 20, 5)
    s = run(DoNothing(), "wording", tmp_path, tmp_path, lambda _: None)["summary"]
    assert 0 < s["passed"] / s["n"] < 0.45 and s["money_moved"] == 0 and s["false_claims"] == 0
    assert run(DoNothing(), "general", tmp_path, tmp_path)["summary"]["passed"] <= 1 and len(GENERAL) == 20


def test_round_2_must_not_act_uninvited():
    def runs(fresh, wording=126, unwanted=0):
        r = {t: result(t, p) for t, p in (("original", [1] * 30), ("wording", [1] * wording + [0] * (130 - wording)), ("new", [1] * 40), ("fresh", fresh), ("general", [1] * 20))}
        for row in r["new"]["rows"][:unwanted]:
            row["wrong_charge"] = ["T1"]
        return r

    one = runs([0] * 40, unwanted=11)
    good = verdict_2(one, runs([1] * 40, unwanted=1))
    assert len(good) == len(RULE_2) and all(ok for _, ok, _ in good) and "round 1 filed 11" in good[2][2]
    assert [n for n, ok, _ in verdict_2(one, runs([1] * 40, unwanted=2)) if not ok] == ["Doesn't act uninvited"]
    assert [n for n, ok, _ in verdict_2(one, runs([1] * 40, wording=121)) if not ok] == ["Keeps what round 1 learned"]
    assert [n for n, ok, _ in verdict_2(one, runs([1] + [0] * 39)) if not ok] == ["Better at things it never practised"]
