#!/bin/sh
set -eu
: "${AIDER_ASSETS:?Use the path to the unpacked asset bundle}"
exec "${PYTHON:-python}" -m tools.baseline "$@"
