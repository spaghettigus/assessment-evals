# Evaluation report

Every model, judge and grader in this report is a scripted function, and the run is offline.

## What is scripted

| Scripted failure                  | What it stands for             | What the harness does  |
| :-------------------------------- | :----------------------------- | :--------------------- |
| Wrong option marked correct       | The model miscalculates        | Repeat fails           |
| Wrong option listed twice         | Careless question writing      | Counted as a rate      |
| Long-winded question              | Careless question writing      | Counted as a rate      |
| A quotation with one word changed | The model misquotes its source | Repeat fails           |
| Reply stopped at the output limit | The answer arrives cut short   | Repeat fails           |
| Timeout                           | The provider hangs once        | Tried again            |
| Two refusals in a row             | The provider throttles         | Repeat is inconclusive |
| Judge that favors slot A          | A judge model's position bias  | Pair becomes a tie     |

## Verdict

**not_a_gate**. This run has not shown that a release is safe, for these reasons:

- scenario 'fraction_sum': 2 of 16 repeats failed
- scenario 'fraction_product': 1 of 16 repeats failed
- scenario 'quote_support': 1 of 16 repeats inconclusive

## Scenarios

| Scenario            | Passes | Rate | 95% interval | Inconclusive | Baseline passes | Against baseline |
| :------------------ | -----: | ---: | -----------: | -----------: | --------------: | :--------------- |
| fraction_sum        |  14/16 |  88% |   64% to 97% |            0 |           12/16 | no_difference    |
| fraction_difference |  16/16 | 100% |  81% to 100% |            0 |           12/16 | better           |
| fraction_product    |  15/16 |  94% |   72% to 99% |            0 |           11/16 | no_difference    |
| quote_support       |  15/15 | 100% |  80% to 100% |            1 |           13/16 | no_difference    |

## Soft checks

| Check                  | Met | Missed | Skipped | Miss rate |
| :--------------------- | --: | -----: | ------: | --------: |
| judge_approves_wording |  34 |      8 |       5 |       19% |
| no_item_flaw           |  46 |      1 |       0 |        2% |

## Failures by class

| Class       | Attempts | Next step                                     |
| :---------- | -------: | :-------------------------------------------- |
| environment |        1 | Run it again                                  |
| throttled   |        2 | Run it again later                            |
| decoder     |        1 | Look at output limits and the response format |
| pipeline    |        2 | Read the failure                              |

- `fraction_sum`, repeat 2, attempt 1: AssertionError: the answer key was rejected: key_does_not_match.
- `fraction_sum`, repeat 3, attempt 1: AssertionError: the answer key was rejected: key_does_not_match.
- `fraction_sum`, repeat 7, attempt 1: TimeoutError: provider timed out. It was retried.
- `fraction_product`, repeat 9, attempt 1: Truncated: response stopped at the output limit.
- `quote_support`, repeat 5, attempt 1: Throttled: provider refused service. It was retried.
- `quote_support`, repeat 5, attempt 2: Throttled: provider refused service.

## Elapsed time

Seconds per attempt, over 66 attempts.

| Statistic       | Seconds |
| :-------------- | ------: |
| Median          |   0.531 |
| 95th percentile |   0.874 |
| 99th percentile |   4.344 |
| Maximum         |   4.344 |

## Model calls

The candidate run made 66 attempts and 62 model calls. An attempt makes one model call unless a scripted provider fault stops it first, which happened 4 times. The judge's calls are not model calls and are not counted.

## Pairwise comparison

20 tasks, each judged twice with the two outputs swapped. The judge prefers a shorter stem when the lengths differ clearly, and otherwise picks slot A.

| Result                               | Tasks |
| :----------------------------------- | ----: |
| Baseline wins                        |     0 |
| Candidate wins                       |     5 |
| Ties, including the disagreements    |    14 |
| Judge errors, left out of every rate |     1 |

The rows add up to the 20 tasks asked. Of the 14 ties, 14 were disagreements: the two orders named different arms, or one said tie.

- Candidate win rate over 19 complete tasks: 26% (12% to 49%).
- The two orders agreed on 26% of complete tasks.
- Slot A was named in 87% of the verdicts on complete tasks that named a winner. The swap rule turns that bias into ties instead of wins.

## Grader agreement

Twelve items are graded by two graders who do not see each other's grades. The items are scripted: a seeded generator draws a true grade for each, and each grader repeats it except for a chance of error (20% and 25%). A third scripted grader adjudicates with the true grade. Rows are the first grader and columns the second.

| Grader 1 \ Grader 2 | sound | minor_flaw | defective |
| :------------------ | ----: | ---------: | --------: |
| sound               |     7 |          0 |         1 |
| minor_flaw          |     2 |          1 |         0 |
| defective           |     0 |          0 |         1 |

- Raw agreement 75%, Cohen's kappa 0.46.
- Defective or usable: raw agreement 92%, kappa 0.62.
- 3 items were graded differently and went to a third grader.

## Final grades

The 3 items below were adjudicated. The other 9 were agreed and keep the grade both graders gave.

| Item    | Grader 1   | Grader 2  | Final grade |
| :------ | :--------- | :-------- | :---------- |
| item-02 | minor_flaw | sound     | minor_flaw  |
| item-05 | minor_flaw | sound     | sound       |
| item-06 | sound      | defective | defective   |
