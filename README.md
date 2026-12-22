# assessment-evals

[![ci](https://github.com/spaghettigus/assessment-evals/actions/workflows/ci.yml/badge.svg)](https://github.com/spaghettigus/assessment-evals/actions/workflows/ci.yml)

This repo checks the answer key on a quiz question by doing the math, because asking a second model only gets a second
opinion. Then I [tested that](python/studies/answer_keys/README.md). Two models caught all 100 wrong answers I planted,
and so did the math. The test was too easy to rank them, so it's a tie, except the math is free. It can't read square
roots, so it skips those and leaves them to a person.

It also checks that a quotation is really in its source, and says whether a prompt change helped. The first rule I used
for that, given 3 new runs against 20 old ones at a 90% pass rate, reported an improvement 64% of the time when nothing
had changed. I scrapped it.

Clean-room illustration simplified from a production system I built solo ([RPGLMS](https://rpglms.com)).

Dillon Augustus Simmons, Ed.D. My research is on [ORCID](https://orcid.org/0009-0002-3390-6581).

Where to start:

1. [How the production system works and is tested](docs/architecture-and-evals.md), with no code.
2. [Doing the math against asking a second model](python/studies/answer_keys/README.md), with 500 questions written by
   a real one.
3. [A sample evaluation report](python/examples/report.md), written by the harness here.
4. [The specs](spec/README.md) and their [test vectors](spec/test-vectors), which every language must pass.

```mermaid
flowchart LR
    M[Model output] --> K[math_verify: is the key right?]
    M --> G[grounding: is the quotation real?]
    K & G --> H[harness: repeated runs, failures by class]
    J[Judge model] -->|a rate, never a failure| H
    H --> S[stats: did the change help?]
    S --> R[Report: fit to release or not]
```

Each check is specified once in [`spec/`](spec/README.md) and written in more than one language, and every version has
to pass the same test vectors.

See also [llm-job-runtime](https://github.com/spaghettigus/llm-job-runtime), which covers running the model calls.

| Module | What it decides | Rust | Python | TypeScript | Dart |
|---|---|:-:|:-:|:-:|:-:|
| [`math_verify`](spec/math_verify.md) | Whether the option marked correct in a computed question is correct, and whether any other option also is | ✓ | ✓ | ✓ | |
| [`grounding`](spec/grounding.md) | Whether a quotation is really in its source, and exactly where | ✓ | ✓ | ✓ | ✓ |
| [`stats`](spec/stats.md) | Whether a change made evaluation results better, worse, or not measurably different | | ✓ | ✓ | ✓ |

The [`harness`](spec/harness.md) is Python only. It runs scenarios several times, records and replays model calls,
and keeps a judge model's opinion as a rate, apart from the checks that can fail a run. It also compares two
candidates blind with each pair judged in both orders (Zheng et al., 2023), measures how far two graders agree,
and decides whether a run is fit to gate a release. Its example writes [this report](python/examples/report.md), in which every
model and judge is a scripted function, so the figures show the harness and say nothing about any real model.

[`item_analysis`](spec/item_analysis.md) is Python only too. Everything else here runs before a student sees a question.
This runs after, on the class's answers: how hard each question was, whether the students who did well on the rest got
it right, whether the key looks wrong, and how consistent the whole quiz is (Cronbach's alpha; Cronbach, 1951). It comes
from my own field, education research. Two studies I co-authored report alpha for their parent and youth survey
scales (Merrill et al., 2025, 2026). Two of the four scales in the 2026 one came out low, and the paper says so. The
tests check the code against published figures for a real exam (Rizopoulos, 2006).

The two gaps in the table are deliberate. Dart is the language of the production system, and it carries the two modules
closest to that code. A fourth copy of the expression parser in Dart, or of four short formulas in Rust, would add
length and show nothing the other implementations do not.

One vector from [`spec/test-vectors/math_verify.json`](spec/test-vectors/math_verify.json) shows the kind of
decision being made. The question asks for 3/4 + 1/8, and the model has written the same number twice:

```json
{
  "id": "claim-second-correct",
  "op": "verify_claim",
  "input": { "relation": "value", "given": "3/4 + 1/8", "options": ["7/8", "0.875", "1/3"], "key": 0 },
  "expected": { "status": "rejected", "reason": "second_correct_option" }
}
```

## The Problem

A model that writes quiz questions and reading material for students can get three things wrong that code can settle
exactly. It can mark the wrong option correct in a computed question, or write a second option that is also correct. It
can attribute a quotation to a source passage that does not contain it. And when a prompt is changed,
the three to ten evaluation runs a team can afford before and after are too few to separate an improvement from
noise unless the comparison is made carefully.

A student who meets a question with a wrong key is taught the wrong thing, and a teacher who finds one has reason
to distrust the rest of the generated unit. Each of the three mistakes has an exact answer that needs no model.
Arithmetic on fractions and polynomials settles the first, a strict string comparison settles the second, and an
interval on the difference between two pass rates (Newcombe, 1998) settles the third.

## Why Each Module Exists

The production system generates lessons, readings and quizzes for teachers, and its output stays a draft until a
teacher commits it.

The statistics module answers a failure I can put a number on. The evaluation harness compared a candidate's pass rate with the
baseline's Wilson interval (Wilson, 1927) as though the candidate's rate were exact. Enumerating every outcome
shows the cost. With a true pass rate of 90% on both sides and nothing changed, 20 baseline runs against 3
candidate runs were reported as an improvement 64% of the time, because three passes out of three is the most
likely candidate result and it lies above the interval of any baseline that failed at least once. The rule now
used puts an interval on the difference itself and reports "too few runs" when the interval includes zero and a
side is short.

| Baseline runs / candidate runs | Old rule: false "better" | Old rule: false "worse" | New rule: false "better" | New rule: false "worse" |
|---|--:|--:|--:|--:|
| 3 / 3 | 19.8% | 2.1% | 0.1% | 0.1% |
| 10 / 10 | 25.5% | 2.5% | 0.5% | 0.5% |
| 20 / 3 | 64.0% | 19.2% | 0.0% | 5.4% |
| 20 / 5 | 51.9% | 11.2% | 0.0% | 3.6% |

These figures are computed by enumeration and not measured, and `python/tests/test_false_flags.py` reproduces
them. The new rule is not free. With three runs a side it detects a real drop from 90% to 50% only 9% of the time,
which is why it says "too few runs" in that case instead of "no difference".

The other two modules are design decisions and answer no single incident. A quotation that has passed through a model returns with its words
intact and its typography changed: straight quotes for curly ones, a hyphen for an em dash, one space where the
source breaks a line. An exact comparison rejects those, and a fuzzy one accepts quotations the source never
contained. For answer keys, a second model can only add another opinion, so the key is checked by computation. In
[the study](python/studies/answer_keys/README.md) that opinion was right every time, so on questions like those the
check earns its place by being free and exact, and not by catching more.

The math check skips anything it cannot compute, and that includes all of history. Once a class has taken the quiz,
its answers say something about those keys too. When a key is wrong, the students who know the material tend to agree
with each other on a different option. `item_analysis` flags a question when more students chose another option than the
marked one, and that option goes with a good score on the rest of the quiz at least as well.

| Students | Wrong key flagged | Good question flagged | Wrong key flagged, tempting | Good question flagged, tempting |
|--:|--:|--:|--:|--:|
| 10 | 78% | 3% | 61% | 6% |
| 30 | 85% | under 1% | 75% | 3% |
| 100 | 97% | under 1% | 87% | 1% |

These come from made-up classes taking a ten-question quiz with one wrong key, and
`python/tests/test_item_analysis.py` reproduces them. "Tempting" means that half of all guesses go to one wrong answer,
and that is the one the key marks. When a wrong key is flagged with 30 students, the option it names is the right one at
least 95% of the time.

The table assumes a quiz of middling difficulty, four options a question, students of mixed ability and nobody skipping.
A hard quiz breaks it. If only half the class knows the easiest answer, and half of the guesses still go to one wrong
one, 30 students catch 36% of the wrong keys, and 17% of the good questions get flagged. When most of a class is fooled,
its answers cannot tell a wrong key from a hard question.

The simpler rule flags any question that the stronger students tend to miss. With 30 students it catches fewer wrong
keys in the plain case (64%), slightly more in the tempting one (79%) and far more on the hard quiz (69%). It also
accuses 13% to 16% of the good questions in the first two and 23% on the hard quiz, and a teacher who keeps rereading
good questions will stop reading the flags.

Real exams show the pattern the rule looks for. In a six-year study at a medical school, when a key was wrong, the right
option had on average been chosen more often than the marked one and fit the stronger students better (Srisomsak et al.,
2025). Checks of this kind are also how those keys were found, so that is support and not proof.

A flag means someone should read the question again. The math check needs no class at all, and it finds the wrong key
before anyone is graded on it.

## Design & Tradeoffs

```mermaid
flowchart LR
    S[spec/*.md] --> V[spec/test-vectors/*.json]
    V --> R[rust]
    V --> P[python]
    V --> T[typescript]
    V --> D[dart]
    R & P & T & D --> G{CI: every vector passes in every language}
```

Every implementation is checked against the shared vectors, and none is checked against another implementation.
A behavior is added by writing it into the spec and the vectors first, and each language then has to pass. The
cost is that one change touches the spec, the vectors and up to four implementations. I accept it for these
modules because they are small and pure, and I would not structure an application this way.

The vectors alone were not enough. All four implementations passed all 157 of the first set, and a review that
then ran the same probe inputs through each found more than a dozen kinds of input on which they still disagreed,
among them a factored answer that one language verified, one rejected and one skipped. Each was settled in the
spec and became a vector.

That review is now a test. [`just differential`](differential/README.md) generates 10,000 inputs from a seed, runs
them through every language and fails on any disagreement. While I was building it, it found one more, which 223
vectors and two reviews had missed: for an equation with a fault on each side, Rust and Python gave a different
reason from TypeScript, and the spec said TypeScript was right. A review then found a second of the same kind, this
time in TypeScript, that the generator had not reached, so I extended the generator as well as fixing the code. The
one difference it permits is in letters added after Unicode 15, which the language runtimes do not all class as
letters yet and which the grounding spec names. Agreement shows that the implementations read the spec the same way
on those inputs. It does not show that they read it correctly.

Text offsets are Unicode code points. Dart and JavaScript index strings by UTF-16 code unit, Rust by byte and
Python by code point, so a span computed in one language is wrong in another unless the unit is fixed. The vectors
include text with emoji before the span, which is where a UTF-16 implementation goes wrong.

A string the math checker cannot read is skipped and never marked wrong. Words, units, roots and anything over a
size limit produce `skipped` with a reason, and the question goes to a person. This keeps the checker small enough
to audit, and it means a `rejected` verdict can be acted on without a person confirming it. The price is coverage:
a question about square roots is not checked at all.

Grounding tolerates typography and nothing else. It does not fold case, normalize Unicode or match approximately,
so a quotation with one changed letter is reported as not found. That is the intended behavior for evidence shown
to students, and it would be the wrong choice for a search feature.

Functions return `skipped`, `invalid` and each drop reason as ordinary values with a reason attached, so a caller
can count them and report what was kept. An exception means the caller made a mistake, such as a missing field.

Every size limit is a parameter with a round default. The inputs are model output, and a short string such as
`(x+y+z)^9999` asks for a very large computation.

## Run the Tests Locally

No API key or network service is used. With [mise](https://mise.jdx.dev) installed:

```sh
mise install     # fetches the pinned toolchains listed in mise.toml
just verify      # format check, lint and tests for every language
```

One language at a time: `just rust`, `just python`, `just typescript`, `just dart`. `just demo` prints the
harness's example report. Each language's directory has a short README with its own commands for anyone not using
mise or just.

## What Is Intentionally Simplified / Out of Scope

Nothing here is copied from the production code. The modules were rewritten from a description of their behavior,
with neutral sample data, and they leave out everything that is specific to the product: prompts, the content
model, the rules for how lessons are structured, and the thresholds tuned against production data.

The production versions do more. The production grounding check also strips Markdown and handles source documents
extracted from PDF. The production evaluation harness calls real models, accounts for their cost and keeps its
runs, and the harness here does none of those. Each spec ends with its own list of what it does not attempt.

The statistics assume independent runs. Runs of one scenario that share a provider outage are not independent, and
the module does not detect that.

## References

Cronbach, L. J. (1951). Coefficient alpha and the internal structure of tests. *Psychometrika, 16*(3), 297–334.

Merrill, R. M., Simmons, D., & Brown, J. L. (2025). Comparison of a pretest versus a retrospective pretest with parents
and children involved in the Strengthening Families Program. *Health Behavior Research, 8*(3).
https://doi.org/10.4148/2572-1836.1308

Merrill, R. M., Simmons, D., Brown, J. L., & Kumpfer, K. L. (2026). Randomized controlled trial of an online gamified
version of the Strengthening Families Program to reduce youth substance abuse. *International Journal of Adolescence and
Youth, 31*(1), Article 2683715. https://doi.org/10.1080/02673843.2026.2683715

Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: Comparison of
eleven methods. *Statistics in Medicine, 17*(8), 873–890.

Rizopoulos, D. (2006). ltm: An R package for latent variable modeling and item response theory analyses. *Journal of
Statistical Software, 17*(5), 1–25.

Srisomsak, V., Sitticharoon, C., Keadkraichaiwat, I., Meethes, S., & Inpaen, I. (2025). Detection of flawed
multiple-choice questions in preclinical medical education using item difficulty and discrimination indices: A six-year
analysis. *BMC Medical Education, 26*(1), Article 92. https://doi.org/10.1186/s12909-025-08204-5

Zheng, L., Chiang, W.-L., Sheng, Y., Zhuang, S., Wu, Z., Zhuang, Y., Lin, Z., Li, Z., Li, D., Xing, E. P., Zhang,
H., Gonzalez, J. E., & Stoica, I. (2023). Judging LLM-as-a-judge with MT-Bench and Chatbot Arena. *Advances in
Neural Information Processing Systems, 36*.

Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the
American Statistical Association, 22*(158), 209–212.
