#!/bin/bash
cd <worktree>
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u PORT \
  ENSEMBLE_SELF_ENV=dev PORT=8079 \
  timeout 300 <canonical-venv> -m pytest \
  "tests/unit/services/test_report_obligation_emission_pins.py::TestWidenedLivenessWalk" \
  --tb=short -q > <scratch> 2>&1
echo "exit=$?"
