#!/bin/sh
set -eu
# Usage from website root: sh tools/check_reference.sh RESEARCH_DIR VALIDATION_JPEG
python -m tools.replay_audit --live "$1/live-checks.json" --out "$1/compare-cpu.json"
python -m tools.baseline --validation "$2"
