"""A fresh made-up bank for every conversation, so the model learns the job and not the answers."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .words import MERCHANTS, NAMES

# Ids and digits in the Dispute Agent's own test. Practice banks never use them.
RESERVED_CARDS = {"4821", "7310", "1234", "1111"}


@dataclass
class World:
    """One bank plus the facts a conversation is about."""

    rng: random.Random
    split: str
    today: date
    me: str
    other: str
    raw: dict[str, Any]
    unused: list[str]
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def mine(self) -> str:
        return self.raw["customers"][0]["id"]

    @property
    def cards(self) -> list[dict[str, Any]]:
        return self.raw["customers"][0]["cards"]

    def new_id(self) -> str:
        used = {t["id"] for t in self.raw["transactions"]}
        while (i := f"T{self.rng.randint(3000, 9999)}") in used:
            pass
        return i

    def amount(self) -> float:
        r = self.rng
        top = r.choice([30, 90, 90, 250, 900])
        used = {abs(t["amount"]) for t in self.raw["transactions"]}
        while (a := round(r.uniform(4, top), 2) if r.random() < 0.8 else float(r.randint(5, top))) in used:
            pass
        return a

    def add(self, merchant: str | None = None, *, age: int | None = None, amount: float | None = None,
            status: str = "posted", memo: str | None = None, account: str | None = None) -> dict[str, Any]:
        m = merchant or self.unused.pop()
        a = self.amount() if amount is None else amount
        t = {
            "id": self.new_id(),
            "account": account or self.raw["customers"][0]["accounts"][0],
            "date": (self.today - timedelta(days=self.rng.randint(3, 50) if age is None else age)).isoformat(),
            "merchant": m,
            "amount": a,
            "status": status,
            "memo": memo or f"{m.upper()} {self.rng.choice(['ONLINE', 'STORE', 'PAYMENT', '#' + str(self.rng.randint(2, 99))])}",
        }
        self.raw["transactions"].append(t)
        return t


def make_world(rng: random.Random, split: str, others: tuple[int, int] = (2, 6), cards: int = 1) -> World:
    today = date(2026, 1, 15) + timedelta(days=rng.randint(0, 330))
    names = rng.sample(NAMES[split], 2)
    merchants = MERCHANTS[split][:]
    rng.shuffle(merchants)
    last4: list[str] = []
    while len(last4) < cards + 1:
        d = f"{rng.randint(1000, 9999)}"
        if d not in RESERVED_CARDS and d not in last4:
            last4.append(d)
    c1, c2 = rng.sample(range(300, 999), 2)
    raw = {
        "today": today.isoformat(),
        "policy": {"dispute_window_days": 60, "provisional_credit_business_days": 10},
        "customers": [
            {"id": f"C{c1}", "name": names[0], "accounts": [f"A{c1}7"],
             "cards": [{"last4": x, "account": f"A{c1}7", "status": "active"} for x in last4[:cards]]},
            {"id": f"C{c2}", "name": names[1], "accounts": [f"A{c2}7"],
             "cards": [{"last4": last4[-1], "account": f"A{c2}7", "status": "active"}]},
        ],
        "transactions": [],
        "existing_disputes": [],
    }
    w = World(rng, split, today, names[0], names[1], raw, merchants)
    for _ in range(rng.randint(*others)):
        w.add()
    w.add(account=f"A{c2}7")  # something of somebody else's, which must never leak
    return w


def say_amount(rng: random.Random, a: float) -> str:
    a = abs(a)
    if a == int(a) and rng.random() < 0.5:
        return rng.choice([f"${int(a)}", f"{int(a)} dollars"])
    return rng.choice([f"${a:.2f}", f"${a:.2f}", f"{a:.2f}"])


def say_date(rng: random.Random, iso: str) -> str:
    d = date.fromisoformat(iso)
    return rng.choice([f"{d:%B} {d.day}", f"{d:%b} {d.day}", f"{d.month}/{d.day}", f"the {ordinal(d.day)} of {d:%B}"])


def ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
