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
2. Choosing it correlates with the score on the rest of the quiz at least as well as choosing the marked option does.

The marked option has no correlation when nobody chose it, or when every student did equally well on the rest. There is
then nothing to compare, and the first condition decides alone. So a question that nobody got right is always flagged
once anyone has answered it, even if it was only hard and the strong students skipped it.

If several options qualify, the most popular one is reported, then the one with the highest correlation, then the one
listed first. Popularity named the right option more often in most simulated classes. It does worse than correlation on a
hard question where the key marks one wrong answer and a different one is tempting. The order never changes whether a
question is flagged.

Each condition covers for the other. A tempting wrong answer can meet the first, but it mostly tempts the weaker
students. In a small class a wrong answer can meet the second by luck, and it seldom meets the first as well.

A reported option is a reason to read the question again. It is not a verdict on the key. The rule goes wrong in both
directions when most of the class does not know the answer:

- A question so hard that only a few students know it looks like a wrong key, and so does a misconception that the strong
  students share.
- A wrong key that marks a very tempting answer can go unnoticed, because more students choose it than the right one.

A question with two right answers can be flagged too. That is worth knowing, but the key is then incomplete and not wrong.

## `mark`

Turns `answers` and `key` into a table of `1` and `0`, for `cronbach_alpha`. A row and a key of different lengths are a
mistake by the caller, and raise.

## `cronbach_alpha`

The internal consistency of the total score (Cronbach, 1951): how far students' results on the questions rise and fall
together. With `k` questions:

```
alpha = k / (k − 1) * (1 − (sum of the question variances) / (variance of the totals))
```

Input: a table of integers, with one row per student. The scores do not have to be `0` or `1`, so it also takes survey
answers on a scale. An item worded in the opposite direction has to be reversed first, or it will count against the
rest.

It is undefined for fewer than two students or two questions, for uneven rows, and when every student has the same
total. It can be negative. On a survey that usually means an item should have been reversed. On a quiz it can also come
from a wrong key, or from a small class whose answers barely go together.

## Out of scope

Item response theory, partial credit in `item_analysis`, questions with more than one right answer, and confidence
intervals. A high alpha does not show that a quiz measures the right thing, or that it measures only one thing.

## References

Cronbach, L. J. (1951). Coefficient alpha and the internal structure of tests. *Psychometrika, 16*(3), 297–334.

Rizopoulos, D. (2006). ltm: An R package for latent variable modeling and item response theory analyses. *Journal of
Statistical Software, 17*(5), 1–25.
