#!/usr/bin/env bash
# UC2's budgets inside a cgroup sized like a mid-range phone's share for one app (docs/use-cases.md,
# "On a device"): memory capped at 100 MB with no swap, two cores' worth of CPU. A process that
# outgrows the cap is killed, which fails the job as surely as the RSS budget does.
#
#   benchmarks/uc2-cgroup.sh world-admin-V.pw can-V.pw
#
# With passwordless sudo (GitHub's runners) it makes a cgroup v2 directly; otherwise it asks
# systemd for a user scope with the same limits. PYTHON defaults to .venv's.
set -euo pipefail
PYTHON=${PYTHON:-"$PWD/.venv/bin/python"}
run=("$PYTHON" benchmarks/budgets.py uc2 --enforce --packs "$@")
if sudo -n true 2>/dev/null; then
  cg=/sys/fs/cgroup/placewise-uc2
  sudo mkdir -p "$cg"
  echo 100M | sudo tee "$cg/memory.max" >/dev/null
  echo 0 | sudo tee "$cg/memory.swap.max" >/dev/null
  echo "200000 100000" | sudo tee "$cg/cpu.max" >/dev/null
  echo "$$" | sudo tee "$cg/cgroup.procs" >/dev/null # this shell, and so what it runs
  echo "cgroup $cg: memory.max $(cat "$cg/memory.max"), cpu.max $(cat "$cg/cpu.max")" >&2
  status=0
  "${run[@]}" || status=$?
  echo "memory.peak $(cat "$cg/memory.peak" 2>/dev/null || echo n/a), events: $(tr '\n' ' ' < "$cg/memory.events")" >&2
  exit "$status"
fi
exec systemd-run --user --scope --quiet -p MemoryMax=100M -p MemorySwapMax=0 -p CPUQuota=200% "${run[@]}"
