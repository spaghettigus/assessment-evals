# How RPGLMS works, and how it's tested

[RPGLMS](https://rpglms.com) is my learning platform. A teacher describes a course, and an AI model drafts its lessons,
readings and quizzes. The teacher edits the drafts, and students work through whatever the teacher approves. This page
follows one of those requests from start to finish. The checks in this repository are small versions of the ones it
goes through.

It's a Flutter app and a Dart server with a package they share, on PostgreSQL. I'm the only engineer. It goes back over
five years, and this codebase dates from September 2024, when I started over in a new repository.

On 2026-12-21, not counting generated code, it had 3,520 test files, 256 database migrations, and 87 checks that read
the source code and fail the build when it breaks one of the project's rules. Each of those checks has a test of its
own.

You won't find production code, prompts, the content model or pricing here. The product's own documentation is at
[rpglms.com/docs](https://rpglms.com/docs).

## One request, start to finish

<!-- diagram: request -->
<picture>
  <source media="(max-width: 700px)" srcset="diagrams/request-narrow.svg">
  <img src="diagrams/request-wide.svg" width="100%" alt="One request, from the teacher’s click to the students. 1. Ask: A teacher asks for a draft. 2. Check limits: If too many are running, it’s refused before any money is spent. 3. Hold credit: The likely cost is set aside first. 4. Save the job: It goes in the database, so a crash can’t lose it. 5. Call the AI: The reply streams in. A stalled call is cut off and tried again. 6. Check it: A question with a wrong answer key is dropped. 7. Settle up: The real cost is charged, and the rest of the hold goes back. 8. Approve: Students see nothing until the teacher approves it.">
</picture>
<!-- end diagram -->

### Checking the limit

A teacher can run a fixed number of jobs at once, and so can a school. The database takes a lock, counts the running
jobs and saves the new one, all in one transaction, so requests that arrive together can't slip past the limit. The
teacher's limit uses a PostgreSQL advisory lock, and the school's uses a row lock. An earlier version counted first
and saved afterward. Requests that arrived together all read the same low count, and all of them got in.

### Money

Credit is set aside before the call and settled afterward at the actual cost, in whole millionths of a dollar. A call
that fails isn't charged. If a call is cut off before the provider says what it cost, RPGLMS estimates the input cost,
marks it as an estimate, and counts it as its own cost, not the teacher's. A teacher's statement is added up from the
ledger and nothing else, so its closing balance can't disagree with what the ledger says.

### Surviving a crash

Long jobs wait in a queue, and their state is kept in the database. If a worker dies, the queue delivers the job again.
If no worker ever finishes it, a cleanup marks it failed, and the teacher gets an error and can try again instead of
watching a spinner. The cleanup only touches jobs that are still unfinished, so a worker that finishes late isn't
overwritten.

### Streaming

The reply arrives a piece at a time. If the model stops writing for too long, the call is cut off. Keep-alive signals
don't count as writing, because a stalled server can go on sending them. I also built a limit on how long the first
word could take, measured it, and switched it off. It was ending calls that would have worked.

### Trying again

Every call in one run of a job draws from the same retry budget, so two layers of retries can't multiply each other.
If the queue delivers the job again, that run gets a new budget. When the provider keeps saying to slow down, calls
wait while one goes through as a test, because the provider is still up. When it keeps returning server errors, calls
fail right away, so the teacher isn't left waiting on something that may be down.

### Checking the draft

Some checks don't need judgment, so code does them. A quotation has to be in its source. If the answer key on a math
question is clearly wrong, the question is dropped before the teacher sees it. If the checker can't read a question,
it leaves it for the teacher and doesn't mark it wrong. Multiple-choice questions are screened for known flaws in how
they're built. When the model suggests a source, RPGLMS looks it up in a public registry or opens its page, and tells
the teacher whether it found that source, something close, or nothing.

### Approval

Nothing the model writes reaches a student until a teacher approves it. Approving a draft saves it in one transaction,
so it can't be half saved.

## How it's tested

There are three kinds of tests.

Unit tests use a fake model. They cover parsing, validation, money and saved state. They're fast and give the same
answer every time, but they can't tell me whether a change to a prompt changed what gets sent to the provider.

Replay tests can. A real run is recorded once. The things that change every time, like ids and timestamps, are swapped
for placeholders, and the recording is played back through the production code in automated tests, which costs
nothing. The list of things that may be swapped is short, so a prompt that changes by accident still fails the test.

Live tests call the real model, to see whether the writing is any good. I trust these the least. One run says little, so
each test runs several times. The comparison with the last version uses an interval on the difference between two pass
rates (Newcombe, 1998), and says "too few runs" when it can't tell. A second model can grade the writing, but its grade
is only reported and can't pass or fail a run, because its opinion of one sample isn't a defect a student would meet.
Failures are sorted before anyone acts on them: if the network or the provider caused it, the test runs again, and if
RPGLMS caused it, the failure gets read. Every live result is read by a reviewer that didn't produce it
before I act on it.

The live tests are still the weak spot. How often the grading model agrees with a person is measured on small samples,
and five runs can't say much about a pass rate.

## Where student data stops

A teacher starts every model call that writes content, and the model works from what a teacher wrote or supplied. Code
that leads to a model call isn't allowed to read what a student did or wrote. The build checks this, and fails if an AI
source file names one of those record types. The server refuses AI to guest accounts and to accounts known to belong to
a child under 13, whatever the app sends.

This has a cost. A hint written for one particular student would need that student's answers, so RPGLMS doesn't have
one. Adding it would take a legal and compliance review before any engineering.

## What this page leaves out

It doesn't say which models I use, what they cost, or how fast they are. The figures above are counts of the codebase.

## Reference

Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: Comparison of
eleven methods. *Statistics in Medicine, 17*(8), 873–890.
