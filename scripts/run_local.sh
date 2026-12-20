#!/usr/bin/env bash
# Start Amazon DynamoDB Local and the Warmline app on http://localhost:8080
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DDB_DIR="${DDB_DIR:-$ROOT/../ddblocal}"
JAVA="${JAVA:-$ROOT/../jre17/bin/java}"

if ! curl -s -o /dev/null http://localhost:8000/ ; then
  echo "starting DynamoDB Local on :8000"
  (cd "$DDB_DIR" && "$JAVA" -Djava.library.path=./DynamoDBLocal_lib -jar DynamoDBLocal.jar -inMemory -port 8000 >/tmp/ddb.log 2>&1 &)
  sleep 4
fi

cd "$ROOT"
export WARM_LINE_ENDPOINT="${WARM_LINE_ENDPOINT:-http://localhost:8000}"
exec python3 -m uvicorn warmline.api:app --host 127.0.0.1 --port "${PORT:-8080}"
