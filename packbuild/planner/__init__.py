"""The pack planner (placewise#21, docs/pack-planning.md): from measured or estimated unit sizes,
decide which data goes in which schema-3 pack, name the packs, derive `requires` and `fallback`,
and hold the release to its asset budget.

    uv run python -m packbuild.planner plan measurements.json --out DIR
    uv run python -m packbuild.planner estimate --index index.json --coverage 2026.11.1.json \\
        --out measurements.json
"""

from .plan import BudgetError, Plan, PlannedPack, plan
from .units import PlanError, Policy, Thresholds, Unit

__all__ = ["BudgetError", "Plan", "PlanError", "PlannedPack", "Policy", "Thresholds", "Unit", "plan"]
