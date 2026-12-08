#!/usr/bin/env bash
# Deterministic stages of the SCOUT daily run. The research stage (reading BBB profiles / websites)
# is done by the SCOUT agent between "prepare" and "finish"; see RUNBOOK.md.
#   bash workflows/daily-lead-generation/run_stage.sh prepare [queue_size]
#   bash workflows/daily-lead-generation/run_stage.sh verify
#   bash workflows/daily-lead-generation/run_stage.sh finish
set -euo pipefail
cd "$(dirname "$0")/../.."
export RUN_DATE="${RUN_DATE:-$(TZ=Europe/London date +%F)}"
case "${1:-}" in
  prepare)
    python3 scripts/lead-research/discover.py
    python3 scripts/lead-research/queue.py --limit "${2:-400}" --size 5
    python3 scripts/lead-research/split_batches.py ;;
  verify)
    python3 scripts/lead-verification/verify.py ;;
  finish)
    python3 scripts/lead-verification/verify.py
    python3 scripts/lead-export/export.py
    python3 scripts/lead-delivery/build_email.py ;;
  *) echo "usage: $0 prepare|verify|finish"; exit 1 ;;
esac
