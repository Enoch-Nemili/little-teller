"""LoRA training on a Mac, learning from every step the assistant takes.

mlx-lm's own trainer scores only the last message of each example. In a tool-using conversation that
throws away the part that matters most, the lookups, so this loop marks every assistant message.
It saves as it goes: stop it with Ctrl-C and run it again to carry on.
"""

from __future__ import annotations

import json
import math
import random
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class Config:
    model: str = "mlx-community/Qwen2.5-1.5B-Instruct-4bit"
    epochs: float = 2.0
    accumulate: int = 4  # conversations per update
    learning_rate: float = 2e-4
    warmup: float = 0.05
    weight_decay: float = 0.01
    clip: float = 1.0
    layers: int = 16
    rank: int = 16
    scale: float = 2.0
    dropout: float = 0.05
    max_tokens: int = 4096
    seed: int = 11
    check_every: int = 100  # conversations between looks at the validation set
    save_every: int = 50


def spans(tokenizer: Any, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> tuple[list[int], list[tuple[int, int]]]:
    """Token ids for a conversation, and where each assistant message starts and ends."""

    def ids(upto: int, prompt: bool = False) -> list[int]:
        return list(tokenizer.apply_chat_template(messages[:upto], tools=tools, add_generation_prompt=prompt, tokenize=True, return_dict=False))

    full, out = ids(len(messages)), []
    for i, m in enumerate(messages):
        if m["role"] != "assistant":
            continue
        before, after = ids(i, prompt=True), ids(i + 1)
        if full[: len(before)] != before or full[: len(after)] != after:
            raise ValueError("this model's chat template rewrites earlier messages, so steps can't be marked")
        out.append((len(before), len(after)))
    return full, out


def load_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def rate(step: int, total: int, c: Config) -> float:
    """Warm up, then ease down to a tenth of the full rate."""
    warm = max(1, int(total * c.warmup))
    if step < warm:
        return c.learning_rate * (step + 1) / warm
    k = (step - warm) / max(1, total - warm)
    return c.learning_rate * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, k))))


def train(data: Path, out: Path, c: Config, limit: int | None = None) -> dict[str, Any]:
    import mlx.core as mx
    import mlx.nn as nn
    import mlx.optimizers as optim
    from mlx.utils import tree_flatten, tree_map, tree_unflatten
    from mlx_lm import load
    from mlx_lm.tuner.trainer import grad_checkpoint
    from mlx_lm.tuner.utils import linear_to_lora_layers

    mx.random.seed(c.seed)
    model, tokenizer = load(c.model)
    model.freeze()
    lora = {"rank": c.rank, "scale": c.scale, "dropout": c.dropout}
    layers = min(c.layers, len(model.layers))
    linear_to_lora_layers(model, layers, lora)
    grad_checkpoint(model.layers[0])  # a little slower, much less memory
    model.train()
    size = sum(v.size for _, v in tree_flatten(model.trainable_parameters()))
    print(f"Training {size / 1e6:.1f}M new numbers on top of {c.model}")

    tools = json.loads((data / "tools.json").read_text(encoding="utf-8"))

    def prepare(name: str) -> list[tuple[list[int], list[tuple[int, int]]]]:
        rows = [spans(tokenizer, r["messages"], tools) for r in load_rows(data / f"{name}.jsonl")]
        kept = [r for r in rows if len(r[0]) <= c.max_tokens]
        if len(kept) < len(rows):
            print(f"  left out {len(rows) - len(kept)} conversations longer than {c.max_tokens} tokens")
        return kept

    train_rows, valid_rows = prepare("train"), prepare("valid")
    mean = sum(len(r[0]) for r in train_rows) / len(train_rows)
    print(f"{len(train_rows)} conversations, {mean:.0f} tokens each on average")

    def tensors(row: tuple[list[int], list[tuple[int, int]]]) -> tuple[Any, Any]:
        ids, marks = row
        n = 128 * math.ceil(len(ids) / 128)  # few distinct sizes, so compiled steps are reused
        mask = [0.0] * n
        for a, b in marks:
            mask[a:b] = [1.0] * (b - a)
        return mx.array([ids + [0] * (n - len(ids))]), mx.array([mask])

    def loss_fn(m: Any, ids: Any, mask: Any) -> tuple[Any, Any]:
        ce = nn.losses.cross_entropy(m(ids[:, :-1]).astype(mx.float32), ids[:, 1:]) * mask[:, 1:]
        n = mask[:, 1:].sum()
        return ce.sum() / n, n

    grad_fn = nn.value_and_grad(model, loss_fn)
    updates = max(1, round(len(train_rows) * c.epochs / c.accumulate))
    seen_target = updates * c.accumulate if limit is None else limit
    opt = optim.AdamW(learning_rate=c.learning_rate, weight_decay=c.weight_decay)
    order: list[int] = []
    rng = random.Random(c.seed)
    while len(order) < updates * c.accumulate:
        pack = list(range(len(train_rows)))
        rng.shuffle(pack)
        order += pack

    out.mkdir(parents=True, exist_ok=True)
    state_file, log_file = out / "state.json", out / "log.jsonl"
    state: dict[str, Any] = {"seen": 0, "best": None, "best_at": 0, "seconds": 0.0}
    if state_file.exists():
        saved = json.loads(state_file.read_text())
        if saved["config"] != asdict(c):
            raise SystemExit(f"{out} was trained with other settings. Use a new folder, or delete it to start again.")
        state = saved["state"]
        model.load_weights(str(out / "last.safetensors"), strict=False)
        opt.init(model.trainable_parameters())
        kept_state: Any = mx.load(str(out / "optimizer.safetensors"))
        opt.state = tree_unflatten(list(kept_state.items()))
        print(f"Carrying on from conversation {state['seen']}")
    else:
        log_file.write_text("")
    (out / "adapter_config.json").write_text(json.dumps(
        {"fine_tune_type": "lora", "num_layers": layers, "lora_parameters": lora, "model": c.model, "training": asdict(c)}, indent=1))

    def note(**kv: Any) -> None:
        with log_file.open("a") as f:
            f.write(json.dumps(kv) + "\n")

    def weights() -> dict[str, Any]:
        return dict(tree_flatten(model.trainable_parameters()))

    def save() -> None:
        mx.save_safetensors(str(out / "last.safetensors"), weights())
        mx.save_safetensors(str(out / "optimizer.safetensors"), dict(tree_flatten(opt.state)))
        state_file.write_text(json.dumps({"config": asdict(c), "state": state}))

    def validate() -> float:
        model.eval()
        total = count = 0.0
        for row in valid_rows:
            value, n = loss_fn(model, *tensors(row))
            mx.eval(value, n)
            total, count = total + value.item() * n.item(), count + n.item()
        model.train()
        return total / count

    if state["seen"] == 0:
        v = validate()
        note(seen=0, valid=v)
        print(f"Before training: validation loss {v:.3f}")
    acc: Any = None
    losses: list[float] = []
    start, began = time.perf_counter(), state["seen"]
    saved_at = start
    while state["seen"] < seen_target:
        (value, _), grads = grad_fn(model, *tensors(train_rows[order[state["seen"]]]))
        acc = grads if acc is None else tree_map(lambda a, b: a + b, acc, grads)
        mx.eval(value, acc)
        losses.append(value.item())
        state["seen"] += 1
        seen = state["seen"]
        if seen % c.accumulate == 0:
            g, _ = optim.clip_grad_norm(tree_map(lambda x: x / c.accumulate, acc), c.clip)
            opt.learning_rate = rate(seen // c.accumulate - 1, updates, c)
            opt.update(model, g)
            mx.eval(model.trainable_parameters(), opt.state)
            acc = None
            if seen % 20 == 0 or seen == 8:
                each = (time.perf_counter() - start) / (seen - began)
                left = each * (updates * c.accumulate - seen) / 60
                print(f"  {seen:>5}/{updates * c.accumulate}  loss {sum(losses) / len(losses):.3f}  "
                      f"{each:.1f}s each, about {left:.0f} min left  ({mx.get_peak_memory() / 1e9:.1f} GB)", flush=True)
                note(seen=seen, loss=sum(losses) / len(losses))
                losses = []
        if seen % c.accumulate == 0 and (seen % c.check_every == 0 or seen == seen_target):
            v = validate()
            note(seen=seen, valid=v)
            better = state["best"] is None or v < state["best"]
            if better:
                state["best"], state["best_at"] = v, seen
                mx.save_safetensors(str(out / "adapters.safetensors"), weights())
            print(f"  {seen:>5}  validation loss {v:.3f}{'  (best so far, saved)' if better else ''}", flush=True)
        if seen % c.accumulate == 0 and (seen % c.save_every < c.accumulate or seen == seen_target):
            now = time.perf_counter()
            state["seconds"], saved_at = round(state["seconds"] + now - saved_at, 1), now
            save()
    return {k: state[k] for k in ("seen", "best", "best_at", "seconds")}
