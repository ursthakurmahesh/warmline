# Warmline

Winter welfare checks for a volunteer street team, with a confidence score you can act on.

A mohalla committee, an NGO or a college NSS group does the same thing every cold wave: a volunteer
knocks on the door of every older person living alone on the street, asks a handful of questions,
and then decides whether this person is fine tonight or needs someone to come back. The data from
that doorstep is patchy. Sometimes a neighbour answers. Sometimes nobody does. Sometimes the room
temperature is a guess. The volunteer still has to decide, at 9 pm, with a list of twenty houses.

Warmline turns one check-in into a risk band, an explicit confidence score, and a decision that
names what is missing. It only lets a check-in clear itself when the data behind it is complete and
first-hand. Everything else escalates with the questions the volunteer still has to ask.

```
   volunteer's check-in                 guardrail                    DynamoDB
 ┌──────────────────────┐        ┌──────────────────────┐      ┌────────────────────┐
 │ 9 signals + sources  │───────▶│ risk band 0-100      │─────▶│ warmline-checkins  │
 │ heating, temperature,│        │ confidence 0.05-0.97 │      │ warmline-escalations│
 │ food, meds, mobility,│        │ decision + questions │      │ warmline-households │
 │ silence, power, alone│        └──────────┬───────────┘      └────────────────────┘
 └──────────────────────┘                   │
                                  ┌─────────▼──────────┐
                                  │ escalate / callback│
                                  │ / clear / ask more │
                                  └────────────────────┘
        EventBridge (21:30 IST) ──▶ Lambda sweep ──▶ "silence is a signal"
```

![An urgent check-in: risk 60, confidence 0.97, visit tonight](docs/screenshot-urgent.png)

## The hard part

Two mistakes do not cost the same. Clearing someone who is in danger can cost a life; sending a
volunteer out on a false alarm costs an evening and some goodwill. So the rule is deliberately
asymmetric:

| Risk band | Confidence | Decision |
|---|---|---|
| URGENT (60+) | 0.50 or more | **Visit tonight** |
| URGENT (60+) | below 0.50 | **Call first, then visit** - thin data never turns into an all-clear |
| WATCH (35-59) | 0.60 or more | **Callback within 6 hours** |
| WATCH (35-59) | below 0.60 | **Call now** |
| OK (under 35) | 0.75 or more | **Cleared, next check in 72 hours** |
| OK (under 35) | below 0.75 | **Do not clear** - ask the missing questions first |

Confidence is not a second risk score. It is built from three things the volunteer can see and
argue with: how much of the signal set is missing, whether the answers came from the resident or
from a neighbour, and how long it has been since someone actually saw the person.

The nightly sweep adds the fourth rule: a household that has gone quiet is not a household that is
fine. Three days without a verified contact re-opens it, five days makes it urgent.

![A low-risk household that still cannot be cleared on second-hand data](docs/screenshot-thin-data.png)

## Where AWS fits

| Piece | What it does |
|---|---|
| **Amazon DynamoDB** | three tables: `warmline-households`, `warmline-checkins`, `warmline-escalations`. Every check-in is written before the decision is returned, so a dropped response never loses a visit. |
| **AWS Lambda** | `warmline.lambda_api.handler` serves the FastAPI app through Mangum; `warmline.sweep.handler` is the nightly job. |
| **API Gateway (HTTP API)** | routes every path to the Lambda. |
| **Amazon EventBridge** | `cron(0 16 * * ? *)` = 21:30 IST, after the volunteers finish the round. |
| **Amazon SNS** | escalation topic the functions publish to. |

`template.yaml` is a SAM template: `sam build && sam deploy --guided` puts the whole thing on AWS
free-tier services. For the demo and for development the same code runs against **Amazon DynamoDB
Local**, AWS's own local DynamoDB, so the SDK calls, table definitions, key schemas and queries are
the ones the Lambda makes in the cloud - only the endpoint changes.

## Run it locally

```bash
# 1. Amazon DynamoDB Local (Java 17+)
curl -sL -o ddb.tar.gz https://d1ni2b6xgvw0s0.cloudfront.net/v2.x/dynamodb_local_latest.tar.gz
mkdir -p ddb && tar xzf ddb.tar.gz -C ddb
(cd ddb && java -Djava.library.path=./DynamoDBLocal_lib -jar DynamoDBLocal.jar -inMemory -port 8000 &)

# 2. the app
pip install -r requirements.txt
./scripts/run_local.sh          # http://localhost:8080

# 3. seed six households and a week of visits
curl -X POST http://localhost:8080/api/reset
```

Run the nightly sweep by hand:

```bash
WARM_LINE_ENDPOINT=http://localhost:8000 python -m warmline.sweep
```

## Tests

```bash
python -m pytest tests -q     # with DynamoDB Local on :8000
```

Twelve tests: the guardrail's decision matrix, the confidence deductions, the bounds, and the
DynamoDB round trip (a check-in that escalates, then a clear check-in that resolves the escalation).

## API

| Route | Purpose |
|---|---|
| `GET /api/state` | households, latest check-in, open escalations, live table counts |
| `POST /api/checkin` | score a check-in, write it, open or resolve an escalation |
| `POST /api/sweep` | run the EventBridge job now |
| `POST /api/reset` | reseed the demo street |
| `GET /api/table/{name}` | raw DynamoDB items for the AWS panel |

## AI tools used

Claude (code generation, review and the demo recording script) and Gemini (design and write-up
review). The scoring, the guardrail and the decisions are deterministic code: no model runs at
request time, so the same check-in always produces the same decision.

## Licence

MIT.
