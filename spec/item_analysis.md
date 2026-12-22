# item_analysis

Classical item analysis: what the scores say about each question once students have answered it. The other checks in
this directory run before a student sees a question. This one needs the students.

It is Python only, and it has no shared vectors. The tests compare it with published output for a real test
(Rizopoulos, 2006) instead. It is a standard research method, and the production system computes neither discrimination
nor alpha.

Scores are a table with one row per student and one column per question. Every row has the same length, and there are
at least two students and two questions. A question a student skipped has to be scored or left out by the caller, because
only the caller knows whether a skip means "wrong" or "ran out of time".

## `item_analysis`

Input: a table in which every score is `0` or `1`. The result is one entry per question, or nothing when the table does not
meet the conditions above.

| Field | Meaning |
|---|---|
| `difficulty` | The share of students who got the question right. A high number is an easy question, whatever the name suggests. |
| `discrimination` | The correlation between a student's score on the question and their score on the rest of the quiz. Undefined when every student has the same score on either one. |
| `check_key` | True when `discrimination` is below zero. |

A question counts toward a student's total, so correlating it with that total flatters it, and on a short quiz it
flatters it a lot. By default the question is left out of the total. `corrected=False` leaves it in, for comparison
with software that reports it that way.

A negative `discrimination` means that the students who did better on everything else did worse on this question. A wrong
answer key does that. So does a question that is misleading, or a small class and bad luck. `check_key` is a reason to
read the question, and not a verdict on it.

## `cronbach_alpha`

How consistently the questions measure one thing (Cronbach, 1951). With `k` questions:

```
alpha = k / (k − 1) * (1 − (sum of the question variances) / (variance of the totals))
```

Input: a table of integers. The scores do not have to be `0` or `1`, so it also takes survey answers on a scale. An
item worded in the opposite direction has to be reversed first, or it will count against the rest.

It is undefined when the table does not meet the conditions above, or when every student has the same total. It can be
negative, which usually means that an item should have been reversed.

Both functions work in integers up to the last step, so the sign of a correlation is exact.

## Out of scope

Item response theory, distractor analysis, partial credit in `item_analysis`, confidence intervals, and missing answers.
A high alpha does not show that a quiz measures the right thing. It shows that the quiz measures something consistently.

## References

Cronbach, L. J. (1951). Coefficient alpha and the internal structure of tests. *Psychometrika, 16*(3), 297–334.

Rizopoulos, D. (2006). ltm: An R package for latent variable modeling and item response theory analyses. *Journal of
Statistical Software, 17*(5), 1–25.
