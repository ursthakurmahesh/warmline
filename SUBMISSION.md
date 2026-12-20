# Warmline - submission write-up

**AWS Winter Hacks 2026 (Bharat Builds Tour) - Mahesh Thakur, IIT Patna**

## The problem

Every cold wave, volunteers across north India do a round of the older people living alone on
their street. A knock, a few questions, and a judgement: is this person safe tonight? The data
from that doorstep is patchy - a neighbour answers instead of the resident, the room temperature
is guessed, the phone has not been answered in days - and the volunteer still has to decide, at
9 pm, with twenty more doors to knock on.

The two mistakes do not cost the same. Clearing someone who is in danger can cost a life. Sending
a volunteer out on a false alarm costs an evening and some goodwill. Most tools built for this
kind of work give a score and leave the judgement to the volunteer, which puts the hardest part
back on the person with the least time.

## What Warmline does

One check-in takes about sixty seconds and covers nine signals: heating, room temperature (and
whether it was measured or guessed), who answered the door, food, medicines, mobility, days since
someone last saw the person, hours of power cut, and whether they are alone overnight.

Warmline returns three things instead of one:

1. **A risk band** (OK / WATCH / URGENT) from a weighted score over those nine signals.
2. **A confidence score**, built from how much of the signal set is missing, whether the answers
   are first-hand, and how stale the visit is. Each deduction is listed in words, so a volunteer
   can argue with it.
3. **A decision the data supports**, not the highest number:

| Risk band | Confidence | Decision |
|---|---|---|
| URGENT | >= 0.50 | Visit tonight |
| URGENT | < 0.50 | Call first, then visit (thin data is never an all-clear) |
| WATCH | >= 0.60 | Callback within 6 hours |
| WATCH | < 0.60 | Call now |
| OK | >= 0.75 | Cleared, next check in 72 hours |
| OK | < 0.75 | Do not clear; ask the missing questions first |

When a check-in cannot be cleared, Warmline does not just refuse: it prints the specific questions
that are missing ("What does a thermometer in the room actually read?"), so the volunteer knows
what to do next instead of what went wrong.

The nightly sweep closes the last gap. A household that has gone quiet is not a household that is
fine: three days without a verified contact re-opens it, five days makes it urgent. It runs as a
Lambda on an EventBridge schedule at 21:30 IST, after the volunteers finish the round.

## The build

- **FastAPI** app (`warmline/api.py`) serving a single-page UI, with the scoring isolated in
  `warmline/scoring.py` so the rule table is one readable file.
- **DynamoDB access** in `warmline/store.py` through boto3: three tables, conditional writes,
  per-household queries, and the escalation lifecycle (open on an escalating decision, resolved
  by a check-in that clears the household).
- **The nightly job** in `warmline/sweep.py`, which is both the Lambda handler and a CLI.
- **Twelve tests** covering the decision matrix, the confidence deductions, the bounds, and the
  DynamoDB round trip against a live DynamoDB Local.

## Where AWS fits

- **Amazon DynamoDB** - `warmline-households`, `warmline-checkins`, `warmline-escalations`. Every
  check-in is written before the decision is returned, so a dropped response never loses a visit;
  the demo video shows the items live in the tables.
- **AWS Lambda** - the API handler (FastAPI wrapped with Mangum) and the nightly sweep.
- **API Gateway (HTTP API)** - routes to the Lambda.
- **Amazon EventBridge** - `cron(0 16 * * ? *)`, 21:30 IST, for the sweep.
- **Amazon SNS** - the escalation topic both functions publish to.

The whole stack is a SAM template (`template.yaml`). For the demo, and for development, the same
code runs against **Amazon DynamoDB Local** - AWS's own local DynamoDB - so the SDK calls, key
schemas and queries are the ones the Lambda makes in the cloud, and only the endpoint changes.
That is why the demo needs no AWS account and still shows real DynamoDB work.

Deploying is `sam build && sam deploy --guided`; the tables, the topic, the schedule and both
functions are defined in the template, on free-tier services.

## What is deliberately not built

- No model at request time. The decision has to be the same every time a volunteer reopens the
  page, and it has to be explainable at a doorstep, so the guardrail is deterministic code.
- No live weather or power data. The signals are what a volunteer can see, plus the city's own
  outage reporting; wiring an outage API in would not change the decision logic.
- No patient data. Warmline records what a volunteer observed, not a diagnosis.

## AI tools used

Claude (code generation, review, and the browser recording script) and Gemini (design and
write-up review). Everything else - the scoring weights, the decision table, the tests and the
AWS wiring - is code you can read in this repository.
