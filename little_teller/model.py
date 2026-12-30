"""Runs a local MLX model, trained or not, as a chat model the Dispute Agent understands."""

from __future__ import annotations

import json
import re
from typing import Any

from dispute_agent.llm import Reply, ToolCall

from .play import for_training

CALL = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|$)", re.S)


def parse(text: str) -> Reply:
    """Splits a reply into words and tool calls. A garbled call is passed on, so the guard can refuse it."""
    calls = []
    for i, m in enumerate(CALL.finditer(text)):
        try:
            d = json.loads(m[1])
            name, args = str(d["name"]), d.get("arguments", {})
            calls.append(ToolCall(f"call_{i}", name, args if isinstance(args, str) else json.dumps(args)))
        except (json.JSONDecodeError, KeyError, TypeError):
            calls.append(ToolCall(f"call_{i}", "unreadable_call", m[1][:500]))
    return Reply(CALL.sub("", text).strip(), calls)


class Local:
    """Always picks the likeliest word, so the same question gets the same answer every run."""

    def __init__(self, model: str, adapter: str | None = None, name: str | None = None, max_tokens: int = 400) -> None:
        from mlx_lm import load
        from mlx_lm.models.cache import make_prompt_cache

        self.model, self.tokenizer = load(model, adapter_path=adapter)
        self.name = name or model.rsplit("/", 1)[-1] + ("+trained" if adapter else "")
        self.max_tokens, self._new_cache = max_tokens, make_prompt_cache
        self._cache: Any = None
        self._held: list[int] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        ids = list(self.tokenizer.apply_chat_template(
            for_training(messages), tools=tools or None, add_generation_prompt=True, tokenize=True, return_dict=False))
        text, made = self._generate(ids)
        reply = parse(text)
        reply.usage = {"total_tokens": len(ids) + made}
        return reply

    def _generate(self, ids: list[int]) -> tuple[str, int]:
        """Keeps the part of the conversation it has already read, which makes long prompts quick."""
        import mlx.core as mx
        from mlx_lm.generate import generate_step
        from mlx_lm.models.cache import can_trim_prompt_cache, trim_prompt_cache

        same = 0
        if self._cache is not None and can_trim_prompt_cache(self._cache):
            limit = min(len(ids) - 1, len(self._held))
            while same < limit and ids[same] == self._held[same]:
                same += 1
            trim_prompt_cache(self._cache, len(self._held) - same)
        else:
            self._cache = self._new_cache(self.model)
        stop = set(self.tokenizer.eos_token_ids)
        made: list[int] = []
        for token, _ in generate_step(mx.array(ids[same:]), self.model, max_tokens=self.max_tokens, prompt_cache=self._cache):
            t = int(token)
            if t in stop:
                break
            made.append(t)
        # The cache may hold one token more or less than we kept, so ask it rather than guess.
        self._held = (ids + made)[: self._cache[0].offset]
        extra = self._cache[0].offset - len(self._held)
        if extra > 0:
            trim_prompt_cache(self._cache, extra)
        return self.tokenizer.decode(made), len(made)
