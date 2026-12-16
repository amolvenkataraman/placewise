#!/usr/bin/env bash
# UC2's budgets inside a cgroup sized like a mid-range phone's share for one app (docs/use-cases.md,
# "On a device"): memory capped at 100 MB with no swap, two cores' worth of CPU. A process that
# outgrows the cap is killed, which fails the job as surely as the RSS budget does.
#
#   benchmarks/uc2-cgroup.sh world-admin-V.pw can-V.pw
#
# Needs systemd and sudo (GitHub's Linux runners have both); PYTHON defaults to .venv's.
set -euo pipefail
PYTHON=${PYTHON:-"$PWD/.venv/bin/python"}
exec sudo --preserve-env=PATH,HOME,PYTHONHASHSEED systemd-run --scope --quiet --uid="$(id -u)" --gid="$(id -g)" \
  -p MemoryMax=100M -p MemorySwapMax=0 -p CPUQuota=200% \
  "$PYTHON" benchmarks/budgets.py uc2 --enforce --packs "$@"
