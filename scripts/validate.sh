#!/bin/sh
# mb-01 validation gate (SPEC §7). POSIX sh + python + standard tools only.
#   validate.sh --starter      -> assert the starter is complete AND crux is unsolved
#   validate.sh --submission   -> assert a candidate's submission is complete
# Exits non-zero on the first failure with a precise message.

set -eu

MODE="${1:---starter}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# pick a python
if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi
# prefer the venv python if present (so pytest deps resolve)
if [ -x ".venv/bin/python" ]; then PY=".venv/bin/python"; fi

fail() { printf 'FAIL: %s\n' "$1" >&2; exit 1; }
ok()   { printf '  ok  %s\n' "$1"; }

require_file() { [ -f "$1" ] || fail "missing required file: $1"; ok "$1"; }
require_dir()  { [ -d "$1" ] || fail "missing required dir: $1";  ok "$1/"; }

check_skeleton() {
  printf '== skeleton ==\n'
  for f in README.md REQUIREMENTS.md SCOPING.md Makefile docker-compose.yml \
           .env.example .gitignore requirements.txt \
           app/__init__.py app/config.py app/bedrock.py app/store.py app/ingest.py \
           tests/conftest.py tests/test_contract.py \
           docs/adrs/0000-adr-template.md docs/adrs/0001-EXAMPLE-store-choice.md \
           docs/diagrams/architecture.md docs/DELIVERABLES.md \
           scripts/validate.sh .github/workflows/validate.yml \
           .github/pull_request_template.md; do
    require_file "$f"
  done
  for d in app data/sample tests docs/adrs docs/diagrams scripts; do
    require_dir "$d"
  done
  # sample corpus is non-empty
  [ "$(ls -A data/sample 2>/dev/null | wc -l | tr -d ' ')" -ge 3 ] \
    || fail "data/sample needs >=3 sample docs"
  ok "data/sample has >=3 docs"
}

check_given_imports() {
  printf '== given code imports clean ==\n'
  BEDROCK_OFFLINE=1 "$PY" - <<'PYEOF' || fail "given code failed to import"
import importlib
for m in ("app.config", "app.bedrock", "app.store", "app.loader"):
    importlib.import_module(m)
from app.config import get_settings
from app.bedrock import BedrockClient
s = get_settings()
v = BedrockClient(s).embed_text(["smoke test"])[0]
assert len(v) == s.embed_dims, "offline embed dim mismatch"
print("  ok  given code imports + offline embed works")
PYEOF
}

crux_unimplemented() {
  # true (0) if every crux fn still raises NotImplementedError
  BEDROCK_OFFLINE=1 "$PY" - <<'PYEOF'
import sys
from app import ingest as c
calls = [
    lambda: c.chunk("x", doc_id="d", source_meta={}),
    lambda: c.embed_chunks([]),
    lambda: c.index([]),
    lambda: c.ingest("data/sample"),
    lambda: c.search("q", 1),
]
unimpl = 0
for fn in calls:
    try:
        fn()
    except NotImplementedError:
        unimpl += 1
    except Exception:
        # some other error still counts as "not the finished crux" for --starter,
        # but we only treat NotImplementedError as the clean unsolved signal.
        pass
sys.exit(0 if unimpl == len(calls) else 1)
PYEOF
}

run_pytest() {
  BEDROCK_OFFLINE=1 "$PY" -m pytest -q "$@"
}

starter() {
  check_skeleton
  check_given_imports
  printf '== crux is UNSOLVED ==\n'
  if crux_unimplemented; then
    ok "all 5 crux functions raise NotImplementedError"
  else
    fail "crux appears implemented (a function did not raise NotImplementedError). Starter must ship unsolved."
  fi
  printf '== contract tests are RED (prove they are real) ==\n'
  if run_pytest >/dev/null 2>&1; then
    fail "contract tests PASSED against the empty crux — tests are not real."
  else
    ok "contract tests fail as expected against the empty crux"
  fi
  printf '\nSTARTER OK — crux unimplemented, tests red as expected\n'
}

submission() {
  check_skeleton
  check_given_imports
  printf '== SCOPING.md filled (not template) ==\n'
  if grep -q "<!-- TEMPLATE -->" SCOPING.md 2>/dev/null; then
    fail "SCOPING.md still contains the <!-- TEMPLATE --> marker — fill it in. If you didn't scope, you don't pass."
  fi
  grep -q "TODO" SCOPING.md && fail "SCOPING.md still has TODO placeholders" || ok "SCOPING.md filled"
  printf '== crux implemented (no NotImplementedError) ==\n'
  if grep -rn "raise NotImplementedError" app/ingest.py >/dev/null 2>&1; then
    fail "app/ingest.py still raises NotImplementedError — implement the crux."
  fi
  ok "no NotImplementedError remains in app/ingest.py"
  printf '== contract tests GREEN ==\n'
  run_pytest || fail "pytest failed — submission must be green."
  ok "pytest green"
  printf '== >=1 real ADR beyond template/example ==\n'
  extra=0
  for f in docs/adrs/*.md; do
    case "$f" in
      *0000-adr-template.md|*0001-EXAMPLE-store-choice.md) : ;;
      *) extra=$((extra+1)) ;;
    esac
  done
  [ "$extra" -ge 1 ] || fail "need >=1 ADR beyond the template + EXAMPLE (e.g. your chunking decision)"
  ok "$extra additional ADR(s) present"
  printf '== architecture diagram edited beyond skeleton ==\n'
  grep -q "<!-- CANDIDATE: replace this skeleton -->" docs/diagrams/architecture.md \
    && fail "architecture.md still has the skeleton marker — add your local + AWS as-if-prod views" \
    || ok "architecture diagram edited"
  printf '\nSUBMISSION OK — scoped, crux implemented, tests green, decisions defended\n'
}

case "$MODE" in
  --starter) starter ;;
  --submission) submission ;;
  *) fail "unknown mode '$MODE' (use --starter or --submission)" ;;
esac
