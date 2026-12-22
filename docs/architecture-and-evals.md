# Architecture and evaluation of the production system

This page describes [RPGLMS](https://rpglms.com), the production system that the modules in this repository are
simplified from. It contains no code from that system and no details of its prompts, content model or pricing.
The product's own documentation is at [rpglms.com/docs](https://rpglms.com/docs).

## What the system is

RPGLMS is an educational platform in which a teacher describes a course and a language model drafts its lessons,
readings and quizzes. The teacher edits the drafts and commits them, and students then work through the course.
The system is a Flutter client, a Dart server and a package they share, on PostgreSQL. I am its only engineer. It goes
back over five years, and this codebase dates from September 2024, when I started over in a new repository.

On 2026-12-21, not counting generated code, it had 3,520 test files, 256 database migrations, and 87 source-level
checks that CI enforces, each with a self-test.

## One request, end to end

```mermaid
flowchart TD
    A[Teacher asks for a draft] --> B["Admission<br/>refused at the cap, before any spend"]
    B --> C[Hold credit]
    C --> D[Durable job]
    D --> E["Streamed model call<br/>retried within a budget"]
    E --> G["Deterministic checks<br/>a question with a wrong key is dropped"]
    E --> K["Settle the cost,<br/>or release the hold"]
    G --> I[Draft shown to the teacher]
    I -->|teacher commits| J[Transactional write]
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

Retries draw on one budget for each run of a job, so the retry layers inside a run cannot multiply. A job that the queue
delivers again starts a new budget. A burst of throttling responses puts the circuit breaker into a pacing mode in which
callers wait and one probe goes through, because the provider is still up. A run of server errors puts it into a refusing
mode, so the teacher is not left waiting on something that may be down.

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

There are three tiers: unit, replay and live.

Unit tests run against fakes and cover parsing, validation, accounting and state handling. They are fast and
deterministic, and they cannot tell me whether a prompt change altered what the pipeline sends to the provider.

Replay tests can. A live run is recorded once, with volatile values such as identifiers and timestamps replaced
by stable placeholders, and is then replayed through the production request code in CI at no cost. The list of
values that may be replaced is short and explicit, so that an unintended change to a prompt still fails the
test.

Live runs show whether the output is any good, and they are the least trustworthy evidence of the three. A
scenario is run several times, because one run says little. The comparison with a baseline uses an interval on
the difference between two pass rates (Newcombe, 1998) and reports "too few runs" when it cannot tell. A model
acting as judge contributes a rate to the report and does not pass or fail a run, because its opinion of one
sample is not a defect a student would meet. A failure is classed before anyone acts on it, as the environment's
(network, throttling) or the pipeline's, because the next step differs: an environmental failure is run again
and a pipeline failure is read. Every live result is read by a reviewer that did not produce it before it
decides anything.

That said, the third tier remains the weak one. A judge's agreement with a person is measured on small samples,
and five runs cannot say much about a pass rate.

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
published. The figures above are counts of the codebase.

## Reference

Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: Comparison of
eleven methods. *Statistics in Medicine, 17*(8), 873–890.
