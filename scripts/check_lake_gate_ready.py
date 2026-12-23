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
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from portfoliosight.data import lake as lake_mod  # noqa: E402
from portfoliosight.data import store as store_mod  # noqa: E402
from portfoliosight.data.calendar import latest_closed_session, trading_days_behind  # noqa: E402
from portfoliosight.jobs.publish_gate import (  # noqa: E402
    publish_allowed,
    started_instant,
    vouched_day,
)

# A record more sessions than this behind the latest closed session is from a sync that stopped:
# the gate would refuse the next nightly's generation (the sync's own late-fund alert count).
STALE_SESSIONS = 5
FIX = "update the laptop's PortfolioSight checkout to #221 or later and let one sync finish"


def lake_gate_ready(store: store_mod.Store, now: datetime) -> tuple[bool, str]:
    """``(ready, reason)`` for the live ``meta/lake.json`` in *store* at *now*: both values are
    there, the record passes the gate for the date it vouches, and that date is fewer than
    STALE_SESSIONS sessions behind the latest closed session."""
    overlay = lake_mod.load_lake(store)
    if overlay.generated_at is None and not overlay.symbols:
        return False, f"no lake record in {lake_mod.LAKE_KEY}; {FIX}"
    if overlay.started_at is None or started_instant(overlay.started_at) is None:
        return False, (
            f"{lake_mod.LAKE_KEY} has no started_at with a UTC offset "
            f"({overlay.started_at!r}); {FIX}"
        )
    vouched = vouched_day(overlay.vouched_through)
    if vouched is None:
        return False, (
            f"{lake_mod.LAKE_KEY} has no vouched_through date ({overlay.vouched_through!r}); {FIX}"
        )
    passes, why = publish_allowed(overlay, vouched)
    if not passes:
        return False, f"{why}; {FIX}"
    latest = latest_closed_session(now)
    behind = trading_days_behind(vouched, latest)
    if behind >= STALE_SESSIONS:
        return False, (
            f"{lake_mod.LAKE_KEY} vouches through {vouched}, {behind} sessions before {latest}: "
            f"the laptop's sync has stopped; {FIX}"
        )
    return True, (
        f"{lake_mod.LAKE_KEY}: started_at {overlay.started_at}, "
        f"vouched_through {overlay.vouched_through}"
    )


def main() -> int:
    store = store_mod.store_from_env()
    if not isinstance(store, store_mod.R2Store):
        print("deploy stopped: the check reads the live lake record in R2 only", file=sys.stderr)
        return 1
    ready, reason = lake_gate_ready(store, datetime.now(UTC))
    if not ready:
        print(f"deploy stopped: {reason}", file=sys.stderr)
        return 1
    print(f"lake record ready for the publish gate: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
