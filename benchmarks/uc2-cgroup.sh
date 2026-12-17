#!/usr/bin/env bash
# UC2's budgets with each measured process inside a cgroup sized like a mid-range phone's share for
# one app (docs/use-cases.md, "On a device"): memory capped at 100 MB with no swap, two cores'
# worth of CPU, run on a reference machine or device, not in CI (`budgets.py uc2 --cap` does the
# same without root). A process that outgrows the cap is killed, which fails as surely as the
# RSS budget does. budgets.py itself runs outside the cap; UC2_WRAP starts each probe inside it.
#
#   benchmarks/uc2-cgroup.sh world-admin-V.pw can-V.pw
#
# With passwordless sudo (GitHub's runners) it makes a cgroup v2 directly; otherwise each probe
# gets a systemd user scope with the same limits. PYTHON defaults to .venv's.
set -euo pipefail
PYTHON=${PYTHON:-"$PWD/.venv/bin/python"}
if sudo -n true 2>/dev/null; then
  cg=/sys/fs/cgroup/placewise-uc2
  sudo mkdir -p "$cg"
  echo 100M | sudo tee "$cg/memory.max" >/dev/null
  echo 0 | sudo tee "$cg/memory.swap.max" >/dev/null
  echo "200000 100000" | sudo tee "$cg/cpu.max" >/dev/null
  echo "cgroup $cg: memory.max $(cat "$cg/memory.max"), cpu.max $(cat "$cg/cpu.max")" >&2
  # into the cgroup as root, then back to this user for the probe
  export UC2_WRAP="sudo -n --preserve-env=PATH,HOME,VIRTUAL_ENV sh -c 'echo \$\$ > $cg/cgroup.procs && exec setpriv --reuid=$(id -u) --regid=$(id -g) --init-groups \"\$@\"' probe"
  status=0
  "$PYTHON" benchmarks/budgets.py uc2 --enforce --packs "$@" || status=$?
  echo "memory.peak $(cat "$cg/memory.peak" 2>/dev/null || echo n/a), events: $(tr '\n' ' ' < "$cg/memory.events")" >&2
  exit "$status"
fi
export UC2_WRAP="systemd-run --user --scope --quiet -p MemoryMax=100M -p MemorySwapMax=0 -p CPUQuota=200%"
exec "$PYTHON" benchmarks/budgets.py uc2 --enforce --packs "$@"
