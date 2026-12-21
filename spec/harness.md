# harness

An evaluation harness for a pipeline that calls a language model. It runs scenarios several times, records and
replays model calls, keeps soft checks apart from hard ones, compares two candidates blind, measures how far two
graders agree, classes failures, decides whether a run is fit to gate a release, and writes a report.

The harness is Python only. It is tested by ordinary unit tests and by one end-to-end example whose report is
checked in, and it has no shared vectors. It uses the three modules above it in this directory: `stats` for every
interval and verdict, and `math_verify` and `grounding` as hard checks in the example.

Nothing here calls a network. A model is any callable that takes a request (a JSON object) and returns a response
(a JSON object), and the tests use scripted ones.

## `item_flaws`

`lint(item)` reports structural flaws in a multiple-choice item. These are flaws of form that a reader can use to
guess the answer or that make the item unfair, taken from published item-writing guidance (Haladyna et al., 2002).
It reports and never blocks: the caller decides what a flaw costs.

An item is `{ "id": str, "stem": str, "options": [str], "key": [int] }`, where `key` lists the indices of the
correct options. The result is a list of `{ "kind": str, "note": str }` in the order below, and every flaw that
applies is reported.

| Kind | Condition |
|---|---|
| `malformed` | Fewer than two options, an empty option after trimming, an empty `key`, or a `key` index outside `options`. Reported alone: no other rule runs. |
| `duplicate_option` | Two options are equal after trimming and lowercasing. |
| `length_cue` | The item has one correct option and at least two others, and the correct option is longer than `ratio` times the mean length of the others **and** longer than that mean by more than `min_gap` characters. Lengths are code points after trimming. Defaults: `ratio` 1.5, `min_gap` 10. |
| `catch_all_option` | An option, trimmed, lowercased and with a final full stop removed, is `all of the above`, `none of the above`, `all of these` or `none of these`. |
| `negative_stem` | The stem contains the whole word `not` or `except` in any letter case, and at least one occurrence is not written in capitals. |
| `template_leak` | The stem or an option contains `{{`, any characters other than a brace, and `}}`: a placeholder that was never filled in. |

Both conditions of `length_cue` are needed. A ratio alone flags `Yes` against `No`, and a gap alone flags an item
whose options are all long.

## `replay`

A live model call is recorded once and replayed in tests at no cost. The replay fails when the pipeline would now
send a different request, which is how a prompt change that nobody intended is caught.

**Normalising.** `normalise(payload)` returns a copy in which volatile values are replaced by placeholders of the
form `<kind:N>`. `N` starts at 0 for each kind and is assigned in depth-first order, object keys in the order they
appear, and the same value always gets the same placeholder within one payload.

| Value | Placeholder kind |
|---|---|
| A string that is, in full, a lowercase UUID | `uuid` |
| A string that is, in full, an ISO 8601 date and time | `time` |
| An integer under the key `seed` | `seed` |
| Any other integer of 10¹² or more (a millisecond timestamp) | `epoch_ms` |
| A string under the key `data` in an object that also has the key `mime_type` | `bytes` |

Everything else is left exactly as it is, including a UUID inside a longer string. A string that already has the
form of a placeholder is left alone, and its number is never given to another value, so normalising twice changes
nothing and two different values never share a placeholder. The list is short on purpose.
Every value the normaliser forgives is a value whose change the replay can no longer see.

**Fixtures.** A fixture is `{ "turns": [ { "label": str, "request": {}, "response": {} } ] }`. `Recorder(model)`
wraps a model, takes a label with each call, and collects the turns. `Replayer(fixture, mode)` is called with a
label and a request and returns the recorded response. Turns that share a label are served in the order recorded.

`mode` has no default, so that a test states how strictly it compares:

- `exact`: the normalised request must equal the normalised recorded request.
- `structural`: the two must have the same keys, the same list lengths and the same type at every leaf. Strings
  may differ. Numbers, booleans and nulls must be equal.

Both modes compare after normalising. In `structural` mode a placeholder matches only a placeholder of the same
kind, so a seed replaced by arbitrary text is still a mismatch. `exact` distinguishes `1`, `1.0` and `true`. A request that does not match
leaves the turn unserved, so the next call with a matching request still gets it.

| Failure | Raised |
|---|---|
| The request does not match under the chosen mode | `FixtureMismatch`, carrying a unified diff of the two requests as indented JSON |
| The label is not in the fixture | `UnknownLabel`, listing the labels that are |
| Every turn under the label has been served | `FixtureExhausted` |

## `soft_check`

A hard check is an assertion: when it fails, the scenario fails. A soft check is an observation with a rate. A
judge model's opinion of one sample is the main case, because it is not a defect a student would meet.

`note(name, outcome, detail="")` records one observation, where `outcome` is `met`, `missed` or `skipped`. A name
may not contain `|` or a line break. A soft check never fails a scenario.

`rates(notes)` gives, for each name, the three counts and `miss_rate = missed / (met + missed)`, which is `None`
when nothing was evaluated. `skipped` is for a check that could not be made, such as a judge call that failed. It
is counted and shown, and it is not in the denominator, so that a provider fault is never read as a pass or as a
miss.

## `pairwise`

Two candidate outputs for the same task are shown to a judge, which names the better one. A judge model favours a
position, and the favoured position differs by model and by task (Zheng et al., 2023). The harness therefore asks
twice, with the candidates swapped, and counts a win only when both orders agree.

`build_pairs(tasks, arm_x, arm_y, seed)` takes a map from task id to the text the judge is shown, and two arms,
each a name and a map from task id to output. It returns two judge requests for every task that both arms have,
and lists the tasks that only one arm has, so that none disappears. Each request shows the task and two outputs
labelled `A` and `B` and nothing that names an arm. A coin flip from the seed decides which arm is `A` in the
first request, and the second request is its swap. The mapping from label to arm is returned beside the requests
and is never inside one. Passing the same name for both arms raises.

A judge is a callable that takes a request and returns `{ "winner": "A" | "B" | "tie" }`. A call that raises, or
that returns anything else, is recorded as a call with no verdict.

`reconcile(pairs)` maps each verdict back to an arm and then decides each task:

| The two orders | Result for the task |
|---|---|
| Both name the same arm | That arm wins |
| Both say tie | Tie |
| Anything else, including one tie and one winner | Tie, counted as `disagreed` |
| Either call has no verdict | Error: left out of every count below |

The summary gives the wins for each arm, the ties, how many of those ties are disagreed ones, the errors, and the
number of complete tasks, so that wins, ties and errors add up to the tasks asked. It also gives the second arm's
win rate over complete tasks, ties included in the denominator, with its Wilson interval, and `swap_agreement`,
the share of complete tasks on which the two orders agreed. Position bias is reported as the share of verdicts with a
winner that named slot `A`, over complete tasks only. It is measured and not corrected: the swap rule already turns a position effect into
a tie.

The cost is twice the judge calls, and a weak but real preference can be lost among the ties.

## `agreement`

Before a grader's labels are used to judge anything, they are compared with a second grader's labels for the same
items. The graders can be people or models. Each grades without seeing the other's grades.

A grade set is a list of `{ "item": str, "grade": str }`. `join(first, second)` pairs them by item and raises
`GradeSetError` when a set is empty, when an item appears twice in one set, or when an item is in one set only. A
join that drops a row without saying so gives a biased result, and every such case is an error.

`agreement(joined, categories)` returns the confusion matrix in the order of `categories`, the raw agreement, and
Cohen's kappa from `stats` (`None` where the spec leaves it undefined). A grade outside `categories` raises.
`collapsed(joined, groups)` computes the same after merging categories, where `groups` maps a new name to the
categories it merges, for a question such as "defective or not". A grade that no group lists raises, even when it
happens to equal a group's name.

`disagreements(joined)` lists the items the graders graded differently, for a third grader to adjudicate.
`finalise(joined, adjudications, partial=False)` gives each item its final grade and where it came from: `agreed`,
or `adjudicated`. It raises when a disagreement has no adjudication, unless `partial` is true, in which case those
items are returned as pending and left out of the final grades. An adjudication for an item the graders agreed on,
or for an unknown item, raises.

## `gate`

A scenario is run several times, and each of those runs is a repeat. A repeat can take more than one attempt,
because an attempt that fails for a reason outside the pipeline is tried again. A failed attempt is classed before
anyone acts on it, because the next step differs by class.

| Class | Raised by the scenario | Next step |
|---|---|---|
| `environment` | `TimeoutError`, `ConnectionError`, `PermissionError` | Run it again |
| `throttled` | `Throttled` (the provider refused service after the retry budget was spent) | Run it again later |
| `decoder` | `Truncated`, or a response that is not valid JSON | Look at output limits and the response format |
| `pipeline` | `BadRequest`, `AssertionError`, and anything not listed above | Read the failure |

The rules are tried in that order, and the last row is the default: a failure nobody recognises is the pipeline's
until it is shown to be something else.

A repeat's outcome is decided by its last attempt. It is `passed` when that attempt passed, `inconclusive` when
it failed as `environment` or `throttled`, and `failed` otherwise. A `BadRequest` is always `failed`, because a
request the provider rejects as malformed fails the same way every time.

`verdict(expected, attempts)` is `gate` only when every expected scenario has at least one attempt, no repeat is
`failed`, no repeat is `inconclusive`, and at least one `passed`. Otherwise it is `not_a_gate`, with the reasons.
A scenario that ran but is not in `expected` still counts. The gate is strict on purpose: one failed repeat in
sixteen is a defect some students will meet, and how often is a question for the rates in the report. A run in which
nothing failed and three repeats were inconclusive has not shown that a release is safe, and it is not reported
as though it had.

`should_stop(outcomes, min_repeats=4, share=0.6)` is true when at least `min_repeats` repeats have finished and
at least `share` of them are inconclusive. The comparison is exact, so 14 of 100 meets a share of 0.14. A run through a provider outage produces no evidence, and stopping it
saves the cost of the rest.

## `runner`

`run(scenarios, repeats, max_attempts=2, clock=time.monotonic, stop_when=None)` runs each scenario `repeats`
times. A scenario is a named callable that takes a context and returns nothing: it raises to fail, and it calls
`context.note(...)` to record a soft check. The context carries the repeat and attempt numbers, counted from 1.
An attempt that fails as `environment` or `throttled` is tried again, up to `max_attempts` attempts for that
repeat. The result holds every attempt with its scenario, repeat, attempt number, elapsed time from the injected
clock, outcome and failure class, and every soft check with the attempt that noted it.

`stop_when` is an optional function of the outcomes of the repeats finished so far, and `should_stop` is the one
intended. It is asked after each repeat. When it returns true the run ends there, the result records that it was
stopped early, and the verdict is `not_a_gate` with that reason.

## `report`

`render(run, baseline=None)` returns Markdown, and the same input always gives the same text.

1. The verdict, with its reasons when it is not a gate.
2. Scenarios: passes over conclusive repeats, the rate with its Wilson interval, and the number of inconclusive
   repeats, which are shown and are not in the rate. Every scenario the verdict counts has a row, expected or not.
   With a baseline, each row also carries the baseline's passes and the verdict of `stats.compare`: `better`,
   `worse`, `no_difference` or `too_few_runs`.
3. Soft checks: met, missed, skipped and the miss rate. Only the attempt that decided a repeat is counted, so a
   retry does not count its checks twice.
4. Failures by class.
5. Elapsed time: the median, 95th and 99th percentiles and the maximum.

`percentile(values, q)` is the nearest-rank percentile for `q` from 0 to 1: the values are sorted and the one at
position `ceil(q × n)`, counting from 1, is returned, with `q = 0` giving the smallest. It is always one of the
observed values.

## Out of scope

Calling a real provider, cost accounting, storing runs between sessions, parallel execution, and any judge
wording. The judge in the example is a scripted function.

## References

Haladyna, T. M., Downing, S. M., & Rodriguez, M. C. (2002). A review of multiple-choice item-writing guidelines
for classroom assessment. *Applied Measurement in Education, 15*(3), 309–333.

Zheng, L., Chiang, W.-L., Sheng, Y., Zhuang, S., Wu, Z., Zhuang, Y., Lin, Z., Li, Z., Li, D., Xing, E. P., Zhang,
H., Gonzalez, J. E., & Stoica, I. (2023). Judging LLM-as-a-judge with MT-Bench and Chatbot Arena. *Advances in
Neural Information Processing Systems, 36*.
