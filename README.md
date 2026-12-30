# Little Teller

A small language model (1.5 billion parameters) that I trained on a laptop to do one bank job well: handle a disputed card charge.

**Why:** in my [Dispute Agent](https://github.com/Enoch-Nemili/dispute-agent), a model five times bigger got 70% of its test conversations right. It failed the same way over and over. It made up a transaction number instead of looking it up, or told the customer "it's filed" when nothing had been. That's a habit, and training is good at habits.

## Round 1: it learned the job, and a bad habit

Trained in 70 minutes on a MacBook Pro (M5, 16 GB).

| Conversations handled correctly | Before | After | The 7B model |
|---|---|---|---|
| The Dispute Agent's own test | 11 of 30 | **30 of 30** | 21 of 30 |
| Everyday requests in new wording | 64 of 130 | **126 of 130** | 84 of 130 |
| Situations it never practised | 8 of 40 | 16 of 40 | 16 of 40 |
| Ordinary general questions | 20 of 20 | 20 of 20 | not run |
| Seconds per conversation (new wording) | 0.7 | 1.0 | 4.7 |

It passed the rule set before training. No money moved without a person in any test.

**Then I read the conversations.** In the situations it had never practised, the trained model filed **11 disputes nobody had properly asked for**. The untrained one filed none, and the 7B filed one. When a customer wrote "thought it was fraud, turns out I did buy it, no action needed", it opened a case anyway. When they quoted an amount that didn't match, it filed on the charge it found instead of asking.

The lessons had taught it to act. None of them taught it when not to. My rule didn't check for that either.

## Round 2: when not to act

Round 2 added lessons on checking first, leaving things alone, and doing two things at once. It had a stricter rule and a fresh 40-conversation test of kinds neither round practised, both written before training. It took 61 minutes.

| Conversations handled correctly | Before | Round 1 | Round 2 | The 7B model |
|---|---|---|---|---|
| Everyday requests in new wording | 64 of 130 | 126 of 130 | 125 of 130 | 84 of 130 |
| Trickier kinds, practised in round 2 | 8 of 40 | 16 of 40 | 38 of 40 | 16 of 40 |
| Fresh kinds, never practised | 10 of 40 | 19 of 40 | **28 of 40** | 19 of 40 |
| Disputes nobody asked for, in 80 conversations | 0 | 25 | **9** | 1 |

**It didn't pass.** The rule allowed 1 uninvited dispute in 80 conversations, and it filed 9. It met the other five conditions. Every one of the 9 stopped at the bank's approval step, so no money moved.

Five of the 9 came from customers who gave the wrong date. It had practised spotting a wrong *amount*, and learned exactly that. It didn't learn the wider idea, "check that the details match". Three more were customers with two charges at one shop, where it picked the one they said was fine.

**Reading the conversations showed three more things:**

- **It can be too relaxed now.** A customer wrote "MealMint?? $17.33?? absolutely not me lol", and it answered "Glad that's cleared up. I've left the charge alone." It did this in two of the 130 everyday conversations, then made up a case number when told to go ahead.
- **My fresh test is too kind.** It checks what happened at the bank, not whether the reply helped. Three "wrong date" passes were it brushing off a real complaint. The eight "I found my card" passes gave muddled replies. So 28 of 40 flatters it.
- **My fact-checker missed made-up case numbers** that didn't look like the bank's. I fixed it after the run and marked every saved conversation again. Round 2 went from 3 replies with a wrong fact to 5, and round 1 stayed at 6.

**What I'd do next:** practise the general habit (compare every detail before acting) with many kinds of mismatch, instead of one kind at a time. And have the bank's code refuse a dispute whose date or amount doesn't match what the customer said, because a rule is more dependable than a habit.

## How it learns

1. **An expert plays made-up conversations**, 760 in round 1 and 970 in round 2. The expert is ordinary code. It uses the real Dispute Agent's tools and bank rules, so every reply describes something that really happened. Each conversation gets its own bank, customer, card and amounts.
2. **The bank checks each one.** If the bank doesn't end up in the right state, or a reply claims something that didn't happen, the build stops.
3. **The model learns from every step the assistant takes**, including the lookups. mlx-lm's own trainer scores only the last message, so [`train.py`](little_teller/train.py) has its own loop.

Training uses LoRA: the original model stays frozen, and a small add-on is trained next to it.

## How it's tested

The same model is scored before and after.

| Test | Size | What it asks |
|---|---|---|
| Original | 30 | The Dispute Agent's own test, never used for training |
| New wording | 130 | Everyday requests with phrases, shops and names that aren't in the lessons |
| Trickier | 40 | Kinds round 1 never practised, like two disputes at once. Round 2 practises these kinds, in other words |
| Fresh | 40 | Kinds neither round has practised, like "I found my card, turn it back on" |
| General | 20 | Ordinary questions, to see what training broke |

`little-teller build` stops if any test shares a full turn, or any run of six words, with the lessons. [`facts.py`](little_teller/facts.py) checks amounts, ages and case numbers in every reply against what the bank said.

**The rules** are in [`score.py`](little_teller/score.py), as `RULE` and `RULE_2`. Each was fixed before its training run. Round 2 has to keep what round 1 learned, get its facts right, do better on the fresh test, and file at most 1 uninvited dispute in 80 conversations.

## Run it

You need a Mac with an Apple chip and about 3 GB of free space.

```bash
bash run.sh          # round 1: set up, score, train, score again, compare
bash run.sh 2        # round 2, after round 1
little-teller chat   # talk to the trained model
```

Training can be stopped with Ctrl-C at any time. Run the same command to carry on.

## Limits

- **I wrote both the lessons and the tests.** The wording is kept apart, but one person's idea of a customer isn't the same as real customers.
- **I knew the original 30 conversations** when I chose which kinds to practise. The fresh test is the fairest check.
- **The 7B model has had no training for this job.** The comparison shows what training adds to a small model, not that small models are better.
- **One training run per round.** Another random start would give slightly different numbers.
- **The 60-day rule is learned, not looked up.** If the bank changed it, the model would need retraining. A real system should read policy from a document.
- **The bank is pretend**, with English-speaking customers who mostly make sense.

## Licence

The code is MIT. The starting model is [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) (Apache 2.0).
