# item_analysis

Classical item analysis: what a class's answers say about each question, and about its answer key. The other checks in
this directory run before a student sees a question. This one needs the students.

It is Python only, and it has no shared vectors. The tests compare it with published output for a real test
(Rizopoulos, 2006) instead. It is a standard research method, and the production system computes neither discrimination
nor alpha.

## `item_analysis`

Input: `answers`, one row per student and one column per question, and `key`, the option marked correct for each question. An
answer is the number of the option the student chose, or nothing for a skip. A skip is marked wrong. The rows and the key
have the same length, and there are at least two students and two questions. The result is one entry per question, or
nothing when the input does not meet those conditions.

| Field | Meaning |
|---|---|
| `difficulty` | The share of students who got the question right. A high number is an easy question, whatever the name suggests. |
| `discrimination` | The correlation between getting the question right and the score on the rest of the quiz. Undefined when every student has the same result on either one. |
| `better_option` | The option that looks more like the right answer than the marked one does. Usually there is none. |

A question counts toward a student's total, so correlating it with that total flatters it, and on a short quiz it
flatters it a lot. By default the question is left out of the total. `corrected=False` leaves it in, for comparison
with software that reports it that way.

### `better_option`

An option is reported when both of these hold:

1. More students chose it than chose the marked option.
2. Choosing it correlates with the score on the rest of the quiz at least as well as choosing the marked option does. An
   undefined correlation counts as zero.

If several options qualify, the one with the highest correlation is reported, then the more popular one, then the one
listed first.

Each condition covers for the other. A hard question with one tempting wrong answer meets the first and not the second,
because it is the weaker students who are tempted. In a small class a wrong answer can meet the second by luck, and it
seldom meets the first as well.

A reported option is a reason to read the question again. It is not a verdict on the key, because a misleading question
can do the same thing.

## `mark`

Turns `answers` and `key` into a table of `1` and `0`, for `cronbach_alpha`. A row and a key of different lengths are a
mistake by the caller, and raise.

## `cronbach_alpha`

How consistently the questions measure one thing (Cronbach, 1951). With `k` questions:

```
alpha = k / (k − 1) * (1 − (sum of the question variances) / (variance of the totals))
```

Input: a table of integers, with one row per student. The scores do not have to be `0` or `1`, so it also takes survey
answers on a scale. An item worded in the opposite direction has to be reversed first, or it will count against the
rest.

It is undefined for fewer than two students or two questions, for uneven rows, and when every student has the same
total. It can be negative, which usually means that an item should have been reversed.

## Out of scope

Item response theory, partial credit in `item_analysis`, questions with more than one right answer, and confidence
intervals. A high alpha does not show that a quiz measures the right thing. It shows that the quiz measures something
consistently.

## References

Cronbach, L. J. (1951). Coefficient alpha and the internal structure of tests. *Psychometrika, 16*(3), 297–334.

Rizopoulos, D. (2006). ltm: An R package for latent variable modeling and item response theory analyses. *Journal of
Statistical Software, 17*(5), 1–25.
