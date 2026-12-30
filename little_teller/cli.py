"""Command line: build the lessons, train, score, compare, and chat."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import click

DATA, DATA_2, RUNS, RESULTS, ORIGINAL = Path("data"), Path("data/round2"), Path("runs"), Path("results"), Path("data/original.yaml")


@click.group()
@click.version_option(package_name="little-teller")
def cli() -> None:
    """Little Teller: teach a small model one bank job, then check if it learned."""


@cli.command()
@click.option("--train", "n_train", default=None, type=int, help="Default: 700 in round 1, 900 in round 2.")
@click.option("--round", "round_", type=click.IntRange(1, 2), default=1, show_default=True, help="2 adds lessons on when not to act.")
def build(n_train: int | None, round_: int) -> None:
    """Make the practice conversations and the tests."""
    folder = DATA if round_ == 1 else DATA_2
    from dispute_agent.evaluate import load_scenarios

    from .build import overlap, write
    from .train import load_rows

    info = write(folder, n_train or (700 if round_ == 1 else 900), 60 if round_ == 1 else 70, round_=round_)
    clash = info["overlap"] + (overlap(load_rows(folder / "train.jsonl"), load_scenarios(ORIGINAL)) if ORIGINAL.exists() else [])
    if clash:
        raise click.ClickException(f"these tests share wording with the lessons: {clash}")
    click.echo(f"{info['train']} practice conversations, all checked by the bank. No test wording appears in them.")


@cli.command()
@click.option("--name", default="teller", show_default=True, help="Folder for this training run.")
@click.option("--model", default=None, help="Another MLX model to start from.")
@click.option("--epochs", type=float, default=None)
@click.option("--round", "round_", type=click.IntRange(1, 2), default=1, show_default=True, help="Which lessons to use.")
@click.option("--limit", type=int, default=None, help="Stop after this many conversations (to time your Mac).")
def train(name: str, model: str | None, epochs: float | None, round_: int, limit: int | None) -> None:
    """Train. Ctrl-C is safe: run it again to carry on."""
    from .train import Config
    from .train import train as go

    c = Config()
    c = replace(c, model=model or c.model, epochs=epochs or c.epochs)
    try:
        click.echo(json.dumps(go(DATA if round_ == 1 else DATA_2, RUNS / name, c, limit)))
    except KeyboardInterrupt:
        click.echo("\nStopped. Run the same command to carry on from the last save.")
        raise SystemExit(130) from None


@cli.command()
@click.argument("label")
@click.option("--adapter", default=None, help="A training run folder. Leave out to score the untrained model.")
@click.option("--model", default=None)
@click.option("--ollama", default=None, help="Score a model served by Ollama instead, such as qwen2.5:7b.")
@click.option("--test", "tests", multiple=True, help="original, wording, new, fresh or general. Default: all.")
def score(label: str, adapter: str | None, model: str | None, ollama: str | None, tests: tuple[str, ...]) -> None:
    """Run the tests and save results/LABEL-TEST.json. Finished tests are skipped."""
    from .score import TESTS, run
    from .train import Config

    todo = [t for t in (tests or tuple(TESTS)) if not (RESULTS / f"{label}-{t}.json").exists()]
    if not todo:
        click.echo(f"{label}: already scored")
        return
    m: Any
    if ollama:
        from dispute_agent.llm import OpenAICompatible

        m = OpenAICompatible(ollama)
    else:
        from .model import Local

        m = Local(model or Config().model, adapter, name=label)
    RESULTS.mkdir(exist_ok=True)
    for t in todo:
        click.echo(f"{label} on {t}: {TESTS[t]}")
        r = run(m, t, DATA_2 if t == "fresh" else DATA, ORIGINAL, click.echo)
        (RESULTS / f"{label}-{t}.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        click.echo(f"  {r['summary']['passed']}/{r['summary']['n']} passed\n")


@cli.command()
@click.argument("before", default="untrained")
@click.argument("after", default="trained")
@click.option("--second", default=None, help="Round 2's label.")
@click.option("--also", multiple=True, help="More labels to show in the table.")
def report(before: str, after: str, second: str | None, also: tuple[str, ...]) -> None:
    """Compare two scored models and apply the rule."""
    from .report import text

    out = text(RESULTS, before, after, also, second)
    (RESULTS / "RESULTS.md").write_text(out, encoding="utf-8")
    click.echo(out)


@cli.command()
@click.option("--adapter", default="runs/teller", show_default=True)
@click.option("--untrained", is_flag=True, help="Talk to the model as it was before training.")
def chat(adapter: str, untrained: bool) -> None:
    """Talk to it as Maya Chen, a customer of the pretend bank."""
    from dispute_agent.agent import Session
    from dispute_agent.bank import Bank
    from dispute_agent.tools import Executor

    from .model import Local
    from .train import Config

    s = Session(Local(Config().model, None if untrained else adapter), Executor(Bank.load(), "C100", "workflow"))
    click.echo("You are Maya Chen. Press Enter on an empty line to finish.\n")
    while q := click.prompt("you", default="", show_default=False).strip():
        t = s.send(q)
        for c in t.tool_calls:
            click.secho(f"   {c['tool']} {c['arguments']}", fg="bright_black")
        click.echo(f"teller: {t.reply}\n")


if __name__ == "__main__":
    cli()
