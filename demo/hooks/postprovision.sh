#!/bin/sh
# azd postprovision hook (macOS/Linux): see hooks/run_bootstrap.py.
set -eu
cd "$(dirname "$0")/.."
exec python3 hooks/run_bootstrap.py "$@"
