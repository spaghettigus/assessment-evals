# Results

Written by `study.py report` from the replies in `data/`. Ranges are 95% intervals.

## What claude-haiku-5-5 wrote

| Problem | Questions | Sound | Wrong answer marked | Two correct | Unreadable |
|---|--:|--:|--:|--:|--:|
| fractions | 100 | 100 | 0 | 0 | 0 |
| nested fractions | 100 | 100 | 0 | 0 | 0 |
| expanding | 100 | 100 | 0 | 0 | 0 |
| long fractions | 100 | 100 | 0 | 0 | 0 |
| long expanding | 100 | 100 | 0 | 0 | 0 |
| all | 500 | 500 | 0 | 0 | 0 |

## What each checker flagged

The first two columns should be high and the third should be zero.

| Checker | Written wrong | Answer moved | Good questions | No answer |
|---|--:|--:|--:|--:|
| math_verify | none | 100 of 100 (96% to 100%) | 0 of 100 (0% to 4%) | 0 |
| claude-haiku-5-5, round 1 | none | 100 of 100 (96% to 100%) | 0 of 100 (0% to 4%) | 0 |
| claude-haiku-5-5, round 2 | none | 100 of 100 (96% to 100%) | 0 of 100 (0% to 4%) | 0 |
| claude-sonnet-5-6, round 1 | none | 100 of 100 (96% to 100%) | 0 of 100 (0% to 4%) | 0 |

claude-haiku-5-5 saw the same 200 questions twice and changed 0 answers.

## What it cost

| Step | Calls | Per 1,000 questions |
|---|--:|--:|
| claude-haiku-5-5, writing | 500 | $0.31 |
| claude-haiku-5-5, checking | 400 | $0.16 |
| claude-sonnet-5-6, checking | 200 | $1.94 |
| math_verify, checking | 0 | $0.00 |

The whole study cost $0.61 at list prices.
