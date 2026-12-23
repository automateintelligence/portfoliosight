"""Stop a backend deploy the live lake record cannot pass (single price source plan, O7).

From #224 the nightly publishes a generation only when ``meta/lake.json`` carries the start of
the synced lake run (``started_at``, with a UTC offset) and the latest date it vouches
(``vouched_through``); only the laptop's lake sync from #221 on writes them. Deployed while the
laptop still runs an older sync, every publish is refused and the TSP funds get no prices, since
the nightly no longer fetches them. Exit 0 when both values are there, else 1 with the reason.
``make deploy-backend`` runs this for every commit that has the gate.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from portfoliosight.data import lake as lake_mod  # noqa: E402
from portfoliosight.data import store as store_mod  # noqa: E402
from portfoliosight.jobs.publish_gate import started_instant, vouched_day  # noqa: E402

FIX = "update the laptop's PortfolioSight checkout to #221 or later and let one sync finish"


def lake_gate_ready(store: store_mod.Store) -> tuple[bool, str]:
    """``(ready, reason)`` for the live ``meta/lake.json`` in *store*."""
    overlay = lake_mod.load_lake(store)
    if overlay.generated_at is None and not overlay.symbols:
        return False, f"no lake record in {lake_mod.LAKE_KEY}; {FIX}"
    if overlay.started_at is None or started_instant(overlay.started_at) is None:
        return False, (
            f"{lake_mod.LAKE_KEY} has no started_at with a UTC offset "
            f"({overlay.started_at!r}); {FIX}"
        )
    if vouched_day(overlay.vouched_through) is None:
        return False, (
            f"{lake_mod.LAKE_KEY} has no vouched_through date ({overlay.vouched_through!r}); {FIX}"
        )
    return True, (
        f"{lake_mod.LAKE_KEY}: started_at {overlay.started_at}, "
        f"vouched_through {overlay.vouched_through}"
    )


def main() -> int:
    ready, reason = lake_gate_ready(store_mod.store_from_env())
    if not ready:
        print(f"deploy stopped: {reason}", file=sys.stderr)
        return 1
    print(f"lake record ready for the publish gate: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
