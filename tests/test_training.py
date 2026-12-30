"""Trains a toy model from scratch. Needs mlx-lm, so it is skipped where that isn't installed."""

import json
import random

import pytest

pytest.importorskip("mlx_lm")

import mlx.core as mx

from little_teller.build import write
from little_teller.kinds import clear
from little_teller.model import Local
from little_teller.play import TOOLS, for_training, play
from little_teller.score import run
from little_teller.train import Config, load_rows, spans, train

from .tiny import make


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    d = tmp_path_factory.mktemp("w")
    write(d / "data", 12, 2)
    rows = load_rows(d / "data/train.jsonl")
    return d, make(d / "model", [json.dumps(r["messages"]) for r in rows] + [json.dumps(TOOLS)]), rows


def config(model, **kw):
    return Config(model=str(model), **{"epochs": 2, "layers": 2, "learning_rate": 5e-3, "scale": 8.0, "dropout": 0.0, "check_every": 12, "save_every": 4, **kw})


def test_only_the_assistant_is_marked(world):
    from mlx_lm import load

    _, model, _ = world
    tok = load(str(model))[1]
    row = {"messages": for_training(play(clear(random.Random(3), "train"))[0])}
    ids, marks = spans(tok, row["messages"], TOOLS)
    said = [tok.decode(ids[a:b]) for a, b in marks]
    assert len(said) == sum(m["role"] == "assistant" for m in row["messages"])
    assert "list_transactions" in said[0] and "file_dispute" in said[1] and all(s.rstrip().endswith("<|im_end|>") for s in said)
    assert not any("tool_response" in s or "Signed-in customer" in s for s in said)


def test_training_learns_stops_and_carries_on(world, capsys):
    d, model, _ = world
    c = config(model)
    train(d / "data", d / "split", c, limit=12)
    assert json.loads((d / "split/state.json").read_text())["state"]["seen"] == 12
    done = train(d / "data", d / "split", c)
    assert done["seen"] == 24 and "Carrying on from conversation 12" in capsys.readouterr().out
    whole = train(d / "data", d / "whole", c)
    log = [json.loads(x) for x in (d / "whole/log.jsonl").read_text().splitlines()]
    valid = [x["valid"] for x in log if "valid" in x]
    assert valid[-1] < valid[0] * 0.9
    assert abs(done["best"] - whole["best"]) < 0.02  # stopping halfway makes no real difference
    with pytest.raises(SystemExit):
        train(d / "data", d / "whole", config(model, rank=4))


def test_trained_model_loads_and_answers(world):
    d, model, _ = world
    plain, taught = Local(str(model), max_tokens=24), Local(str(model), str(d / "whole"), max_tokens=24)
    ids = mx.array([[1, 5, 9, 200, 41]])
    assert mx.abs(plain.model(ids) - taught.model(ids)).max().item() > 0.1  # the adapter really is loaded
    few = json.loads((d / "data/test_wording.json").read_text())[::33]
    (d / "few").mkdir()
    (d / "few/test_wording.json").write_text(json.dumps(few))
    r = run(taught, "wording", d / "few", d, lambda _: None)
    assert r["summary"]["n"] == len(few) and r["summary"]["money_moved"] == 0


def test_remembering_the_prompt_changes_nothing(world):
    from mlx_lm import generate

    d, model, rows = world
    m = Local(str(model), str(d / "whole"), max_tokens=16)
    prompts = [
        list(m.tokenizer.apply_chat_template(r["messages"][:k], tools=TOOLS, add_generation_prompt=True, return_dict=False))
        for r in rows[:3]
        for k in (2, 4)
        if len(r["messages"]) >= k and r["messages"][k - 1]["role"] != "assistant"
    ]
    assert m._generate(prompts[0])[0] == generate(m.model, m.tokenizer, prompt=prompts[0], max_tokens=16)  # same as the library
    warm = [m._generate(p) for p in prompts]
    cold = []
    for p in prompts:
        m._cache = None
        cold.append(m._generate(p))
    assert warm == cold
