# Is it better to do the math, or ask a second model?

This repo checks the answer key on a computed quiz question by doing the math. The reason I gave was that asking a
second model only gets a second opinion. I had not tested that, so I did.

It was a tie.

| Checker | Moved answers caught | Good questions flagged by mistake | Cost per 1,000 questions |
|---|--:|--:|--:|
| `math_verify`, in this repo | 100 of 100 | 0 of 100 | free |
| Claude Haiku 5.5 | 100 of 100, twice | 0 of 100, twice | $0.16 |
| Claude Sonnet 5.6 | 100 of 100 | 0 of 100 | $1.94 |

The full tables are in [`report.md`](report.md).

## What I did

Code in [`study.py`](study.py) made up 500 fraction and polynomial problems, such as `(5/12 - 2/5) / (8/12 + 4/10)`
and `(6x - 5)(x^2 - 9x - 4)(x^2 + 5x + 6)`. Claude Haiku 5.5 wrote a multiple-choice question for each one and marked
the answer. The plan was to see who caught the wrong ones. There were none in 500, which still leaves room for a true
rate as high as 1 in 130.

That left nothing for a checker to catch, so I took 100 of the questions and moved the mark to a wrong option. Each
checker saw those and 100 good ones, shuffled together, and was asked whether the marked answer was right. Haiku saw
the whole set twice and did not change its mind once.

The right answers were worked out by separate code that shares nothing with `math_verify`. A check graded by itself
always passes.

## What I take from it

For quiz arithmetic at this level, these two models do not need `math_verify` to save them. I would still run it. It
costs nothing, it gives the same verdict every time, and it says why it rejected a question. If I were already paying
for a second model to read every question, I would not expect the math check to find much that model had missed.

## What it does not show

- **Which checker is better.** Everyone got everything right, so this test was too easy to rank them.
- **Anything about questions `math_verify` cannot read.** Every problem here is one it can. It skips square roots and
  word problems, and a model does not have to.
- **How a bad question looks in real use.** I made the bad ones by moving the mark at random. A mistake a model makes
  by itself could be harder for a model to see.
- **Other models, or other prompts.** I used two models on their default settings, with one short prompt for each job.
- **Anything about the production system.** The problems and both prompts were written for this study. None of it comes
  from the product, and the models here are not a statement about the ones it uses.

I tried two small batches of 20 questions first. The first one had no mistakes, so I replaced two of the five kinds of
problem with harder ones before the real run. I did not keep making them harder after that. I could have gone on until
something broke, but nobody assigns a twelve-step fraction problem, and I would have been shopping for a result.

## Run it

Rebuilding the tables from the saved replies is free and sends nothing to a model:

```sh
just study
```

A test fails if `report.md` and the saved replies in [`data/`](data) ever disagree. To make new calls, move `data/`
aside and sign in (`ant auth login`, or set `ANTHROPIC_API_KEY`;
[instructions](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)). The run stops before it
spends $2:

```sh
cd python && mkdir -p studies/answer_keys/data
uv run --with anthropic python studies/answer_keys/study.py run
```

The replies here were collected on December 22, 2026 and cost $0.61.
