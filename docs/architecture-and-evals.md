# Architecture and evaluation of the production system

This page describes [RPGLMS](https://rpglms.com), the production system that the modules in this repository are
simplified from. It contains no code from that system and no details of its prompts, content model or pricing.
The product's own documentation is at [rpglms.com/docs](https://rpglms.com/docs).

## What the system is

RPGLMS is an educational platform in which a teacher describes a course and a language model drafts its
lessons, readings and quizzes. The teacher edits the drafts and commits them, and students then work through the
course. I am its only engineer. Most of its code was written with AI coding agents working under rules, command
guards and review steps that I designed, and that harness is part of what I engineered.

| | |
|---|---|
| Application code | About 1.1 million lines of Dart, not counting generated code: a server, a Flutter client and a shared package |
| Tests | About 1.6 million lines in 3,520 test files |
| History | About 22,900 commits since September 2024 |
| Schema | 256 migrations on PostgreSQL |
| Project rules enforced in CI | 87 source-level checks, each with a self-test |

The counts were taken on 2026-12-21 and exclude generated code.

## One request, end to end

```mermaid
flowchart TD
    A[Teacher asks for a draft] --> B[Admission]
    B -->|cap reached| B1[Refused before any spend]
    B --> C[Hold credit]
    C --> D[Durable job]
    D --> E[Streamed model call]
    E -->|throttled or stalled| F[Retry within a budget]
    F --> E
    E --> G[Deterministic checks]
    G -->|answer key decisively wrong| H[Question dropped]
    G --> I[Draft shown to the teacher]
    I -->|teacher commits| J[Transactional write]
    E --> K[Settle actual cost]
    F -->|budget spent| L[Release the hold]
```

### Admission

A teacher may run a fixed number of generations at once, and so may a school. The count and the insert of the new
job happen in one transaction that takes a lock first: a PostgreSQL advisory lock for the teacher's cap and a row
lock for the school's. An earlier version counted first and inserted afterwards, and parallel requests each read a
count below the cap and were all admitted.

### Credit

Money is held before the call and settled afterwards at the actual cost, in whole millionths of a
dollar. A call that fails is not charged. The statement a teacher sees is derived from the ledger alone, so its
closing balance cannot differ from what the ledger records.

### Durable jobs

The work runs on a queue, and its state lives in the database. The queue delivers a job again
when its worker dies. If no worker ever finishes it, a sweep marks the job failed, and the teacher sees an error
and can retry instead of watching a spinner. The sweep's write is conditional on the job still being unfinished,
so a worker that finishes late is not overwritten.

### Streaming

The reply is streamed and reassembled. The call is cut off when the model stops producing content
for too long, and keep-alive pings do not count as content, because a stalled backend can go on sending them. A
separate limit on the time to the first token was built, measured and switched off: it ended calls that would have
succeeded.

### Retries

Retries draw on a budget per job, so stacked retry layers cannot multiply. A burst of throttling
responses puts the circuit breaker into a pacing mode in which callers wait and one probe goes through. A run of
server errors puts it into a refusing mode. The two are separate because waiting out a throttle costs the teacher
nothing, whereas waiting on a broken service wastes their time.

### Deterministic checks

Code checks what code can check. A quotation must be found in its source. A computed question whose answer key is
decisively wrong is dropped before the teacher sees the draft, and one the checker cannot read is left for the
teacher and is not marked wrong. Multiple-choice items are screened for known structural flaws. A reference the
model proposes is looked up in a public registry, or its page is fetched, and the teacher is told whether it was
confirmed, whether only a near match was found, or that nothing was.

### Commit

Nothing a model writes reaches a student until a teacher commits it, and the commit is one
transaction.

## How it is tested

There are three tiers, and each exists because the one before it cannot answer a question.

Unit tests run against fakes and cover parsing, validation, accounting and state handling. They are fast and
deterministic, and they cannot tell me whether a prompt change altered what the pipeline sends to the provider.

Replay tests answer that. A live run is recorded once, with volatile values such as identifiers and timestamps
replaced by stable placeholders, and is then replayed through the production request code in CI at no cost. The
list of values that may be replaced is short and explicit, so that an unintended change to a prompt still fails
the test.

Live runs answer the last question, whether the output is any good, and they are the least trustworthy evidence of
the three. A scenario is run several times, because one run says little. The comparison with a baseline uses an
interval on the difference between two pass rates (Newcombe, 1998) and reports "too few runs" when it cannot tell.
A model acting as judge contributes a rate to the report and does not pass or fail a run, because its opinion of
one sample is not a defect a student would meet. A failure is classed before anyone acts on it, as the
environment's (network, throttling) or the pipeline's, because the next step differs: an environmental failure is
run again and a pipeline failure is read. Every live result is read by a reviewer that did not produce it before
it decides anything.

That said, the third tier remains the weak one. A judge's agreement with a person is measured on small samples,
and a rate from five runs is still a rate from five runs.

## Where student data stops

Every model call that writes content is started by a teacher and is built from material a teacher wrote or
supplied. No
code path that leads to a model call may read a record of what a student did or wrote, and that rule is a build
check: the build fails if an AI source file names one of those record types. Accounts known to belong to a child
under 13, and guest accounts, are refused AI features at the server whatever the client sends.

The boundary has a cost. Features that would need a student's answers, such as a hint written for one student, are
not built, and adding one would need a legal and compliance review before any engineering.

## What this page leaves out

Prompts, the content model, model and pricing choices, and measured provider latencies and costs are not
published. The figures above are counts of the codebase, and the statistics in this repository are computed and
not measured.

## Reference

Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: Comparison of
eleven methods. *Statistics in Medicine, 17*(8), 873–890.
