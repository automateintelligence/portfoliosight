"""The nightly run (spec 5.4; single price source spec 2026-11-16, section 3.1): build the preset
tensors from the store, publish behind the gate, prune.

    python -m portfoliosight.jobs.nightly

It fetches no prices. The laptop keeps every record (``scripts/sync_lake.py``, which also
fetches TSP) and records the lake run it synced in ``meta/lake.json``; this job reads the store
only. Steps: (1) ``D_G`` and ``G``; apply the lake overlay, recompute every status against
``D_G`` and write the catalog. A generation already published skips to step 3. (2) Ask the
publish gate (``portfoliosight/jobs/publish_gate.py``): unless the lake run started after the
close of ``D_G``'s session and vouches ``D_G`` or later, nothing is built or published, the
reason is recorded in ``meta/status.json`` (step ``publish``), ``meta/current.json`` stays as it
is and the entry point exits 1. Otherwise write ``meta/{G}/generation.json`` if absent, build
every preset tensor whose key is missing, and only when all of them exist (every preset in
``data/presets.json`` at each of the six lookbacks) write ``meta/{G}/presets.json`` and switch
``meta/current.json``. A preset fund the catalog does not serve (say ``stale``) does not stop a
build: the tensor lists it as set aside. (3) Delete every generation older than the previous
one (its metadata, tensors and models; never a record under ``prices/`` or ``archive/``),
except those ``meta/pinned.json`` names. (4) Write ``meta/status.json``. (5) Evict the scratch
cache. A rerun after an interruption resumes at the first missing tensor; nothing under
``meta/{G}/`` is ever rewritten.

"The previous one" is the generation ``meta/current.json`` pointed at before the last switch,
which visitors may still hold. ``meta/previous.json`` records it just before each switch;
a generation that was started and never published is not it.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from portfoliosight.api.hashing import universe_hash
from portfoliosight.api.presets import (
    LOOKBACKS,
    preset_definitions,
    preset_funds,
    presets_body,
    tensor_key,
)
from portfoliosight.api.queue import BUILD_FAILED, build_job
from portfoliosight.api.settings import EngineSettings, SettingsError
from portfoliosight.data import cache as cache_mod
from portfoliosight.data import lake as lake_mod
from portfoliosight.data import manifest as manifest_mod
from portfoliosight.data import store as store_mod
from portfoliosight.data.calendar import generation_date, generation_id
from portfoliosight.data.manifest import Manifest
from portfoliosight.data.secrets import RedactingFilter, install_redaction, redacted_traceback
from portfoliosight.engine import ENGINE_VERSION
from portfoliosight.engine.caps import RULE
from portfoliosight.engine.stats import EW_HALFLIFE_DAYS
from portfoliosight.engine.windows import LOOKBACK_ROWS
from portfoliosight.jobs.build import BuildRefused, generation_key
from portfoliosight.jobs.publish_gate import publish_allowed

logger = logging.getLogger(__name__)
install_redaction([logger.name])

CURRENT_KEY = "meta/current.json"
STATUS_KEY = "meta/status.json"
PREVIOUS_KEY = "meta/previous.json"
PINNED_KEY = "meta/pinned.json"
FIXED_NOW_ENV = "PS_FIXED_NOW"
MAX_STATUS_ERRORS = 200
MAX_ERROR_CHARS = 300
VIEW_ATTEMPTS = 5  # rewrites of meta/symbols.json while the manifest keeps changing under it
_GENERATION_RE = re.compile(r"(\d{4}-\d{2}-\d{2})-([0-9.]+)")
# Where a generation keeps its keys: metadata, tensors, and the volatility model's files.
GENERATION_PREFIXES = ("meta/", "tensors/", "models/")

BuildFn = Callable[..., object]
Clock = Callable[[], datetime]


def presets_key(generation: str) -> str:
    return f"meta/{generation}/presets.json"


def _current(store: store_mod.Store) -> str | None:
    try:
        pointer = store_mod.get_json(store, CURRENT_KEY)
    except KeyError:
        return None
    return pointer.get("generation") if isinstance(pointer, dict) else None


def _order(generation: str) -> tuple[str, tuple[int, ...]]:
    """Sort key of a generation id: its date, then its engine version."""
    day, version = generation[:10], generation[11:]
    return day, tuple(int(part) for part in version.split(".") if part)


def stored_generations(store: store_mod.Store) -> list[str]:
    """Every generation with a key under ``meta/``, ``tensors/`` or ``models/``, oldest first."""
    found: set[str] = set()
    for prefix in GENERATION_PREFIXES:
        for key in store.list(prefix):
            parts = key.split("/")
            if len(parts) >= 3 and _GENERATION_RE.fullmatch(parts[1]):
                found.add(parts[1])
    return sorted(found, key=_order)


def previous_generation(store: store_mod.Store, current: str) -> tuple[bool, str | None]:
    """``(known, previous)``: the generation published before ``current``, when it is recorded.

    ``known`` is False when ``meta/previous.json`` is absent or was written for another switch
    (a run that died between writing it and switching the pointer); nothing may be pruned then.
    """
    try:
        record = store_mod.get_json(store, PREVIOUS_KEY)
    except KeyError:
        return False, None
    if not isinstance(record, dict) or record.get("current") != current:
        return False, None
    previous = record.get("previous")
    return True, previous if isinstance(previous, str) else None


def pinned_generations(store: store_mod.Store) -> set[str] | None:
    """The generations ``meta/pinned.json`` keeps as rollback points: ``{"generations": [...]}``.

    Empty when the file is absent; ``None`` when it cannot be read as that shape.
    """
    try:
        record = store_mod.get_json(store, PINNED_KEY)
    except KeyError:
        return set()
    except ValueError:
        return None
    names = record.get("generations") if isinstance(record, dict) else None
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return None
    return set(names)


def prune_generations(store: store_mod.Store, current: str) -> list[str]:
    """Delete every generation older than the previous one; returns those deleted.

    Kept: ``current``, the generation published before it, anything newer than ``current``
    (a generation being built) and every generation ``meta/pinned.json`` names. Without a record
    of the previous generation, or with a pin file that cannot be read, nothing is deleted.
    """
    known, previous = previous_generation(store, current)
    pinned = pinned_generations(store)
    if not known or pinned is None:
        return []
    doomed = [
        generation
        for generation in stored_generations(store)
        if _order(generation) < _order(current)
        and generation != previous
        and generation not in pinned
    ]
    for generation in doomed:
        for prefix in GENERATION_PREFIXES:
            for key in store.list(f"{prefix}{generation}/"):
                store.delete(key)
    return doomed


def _generation_meta(generation: str, d_g: date, created_at: datetime) -> dict[str, Any]:
    """``meta/{G}/generation.json``; ``engines`` are those the presets compute (``PS_ENGINES``)."""
    return {
        "generation": generation,
        "asof": d_g.isoformat(),
        "engine_version": ENGINE_VERSION,
        "engines": list(EngineSettings.from_env().engines),
        "bounds_rule": RULE,
        "lookbacks": {
            lookback: {
                "rows": rows,
                "ew_halflife_days": EW_HALFLIFE_DAYS if lookback == "ew" else None,
            }
            for lookback, rows in LOOKBACK_ROWS.items()
        },
        "created_at": created_at.isoformat(),
    }


def _error_text(exc: BaseException) -> str:
    return RedactingFilter().redact(f"{type(exc).__name__}: {exc}")[:MAX_ERROR_CHARS]


def write_catalog(store: store_mod.Store, d_g: date, catalog_at: datetime) -> None:
    """Apply the lake overlay to the stored catalog, restatus every entry against ``d_g`` and
    write it back with its symbols view (the laptop sync writes both the same way).

    The manifest is rewritten by a conditional read-modify-write from the stored bytes, never
    from a copy held during the run, so an entry the sync wrote meanwhile is kept. The view is
    written after it, and when the manifest changed under it (the sync wrote both in between),
    written again from the manifest as stored then, so the view left is never older than the
    manifest. A store with no catalog yet is left without one.
    """
    if not store.exists(manifest_mod.MANIFEST_KEY):
        return

    def change(stored: Any) -> dict[str, Any]:
        manifest = Manifest.model_validate(stored or {})
        lake_mod.apply_lake(manifest, lake_mod.load_lake(store), d_g)
        manifest_mod.restatus(manifest, d_g)
        return manifest.to_json()

    written = store_mod.update_json(store, manifest_mod.MANIFEST_KEY, change)
    for _ in range(VIEW_ATTEMPTS):
        view = manifest_mod.symbols_view(Manifest.model_validate(written), catalog_at)
        store_mod.put_json(store, manifest_mod.SYMBOLS_KEY, view)
        stored = store_mod.get_json(store, manifest_mod.MANIFEST_KEY)
        if stored == written:
            return
        written = stored


def _build_presets(
    store: store_mod.Store, generation: str, build: BuildFn, errors: list[dict[str, str]]
) -> tuple[dict[str, float], dict[str, int], bool]:
    """Build every missing preset tensor; ``(seconds, built, complete)`` per preset id.

    A build that raises is recorded and the run goes on to the next key: publication needs all
    of them anyway. An interruption that is not an ``Exception`` ends the run here.
    """
    seconds: dict[str, float] = {}
    built: dict[str, int] = {}
    complete = True
    for preset in preset_definitions():
        funds = preset_funds(preset)
        uhash = universe_hash(funds)
        started = time.perf_counter()
        built[preset.id] = 0
        for lookback in LOOKBACKS:
            key = tensor_key(generation, uhash, lookback)
            if store.exists(key):
                continue
            try:
                build(
                    store,
                    generation,
                    uhash,
                    lookback,
                    funds,
                    universe_name=preset.name,
                    preset_id=preset.id,
                )
            except Exception as exc:
                code = exc.code if isinstance(exc, BuildRefused) else BUILD_FAILED
                logger.error("preset %s %s: %s: %s", preset.id, lookback, code, _error_text(exc))
                errors.append(
                    {
                        "step": "build",
                        "preset": preset.id,
                        "lookback": lookback,
                        "error": f"{code}: {_error_text(exc)}",
                    }
                )
            if store.exists(key):
                built[preset.id] += 1
            else:
                complete = False
        seconds[preset.id] = round(time.perf_counter() - started, 3)
    return seconds, built, complete


def run(
    *,
    store: store_mod.Store,
    now: datetime,
    build_fn: BuildFn | None = None,
    clock: Clock | None = None,
) -> dict[str, Any]:
    """One nightly run against ``store``; returns what it wrote to ``meta/status.json``.

    ``now`` is the timezone-aware start of the run; ``D_G`` and ``G`` derive from it. ``build_fn``
    builds and writes one tensor (default ``portfoliosight.api.queue.build_job``). ``clock`` is
    the time during the run (default ``now`` plus the monotonic time elapsed since the call).
    No price is fetched: the run reads the store only. ``gate`` in the status is the publish
    gate's reason (``None`` when the generation was already published).
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    build = build_fn if build_fn is not None else build_job
    begun = time.monotonic()

    def elapsed() -> datetime:
        return (now + timedelta(seconds=time.monotonic() - begun)).astimezone(UTC)

    tick: Clock = clock if clock is not None else elapsed

    d_g = generation_date(now)
    generation = generation_id(d_g, ENGINE_VERSION)
    errors: list[dict[str, str]] = []
    status: dict[str, Any] = {
        "started": now.astimezone(UTC).isoformat(),
        "finished": None,
        "D_G": d_g.isoformat(),
        "generation": generation,
        "published": _current(store) == generation,
        "gate": None,
        "preset_build_seconds": {},
        "preset_tensors_built": {},
        "pruned": [],
        "errors": errors,
        "error_count": 0,
    }

    def write_status() -> None:
        status["error_count"] = len(errors)
        status["errors"] = errors[:MAX_STATUS_ERRORS]
        store_mod.put_json(store, STATUS_KEY, status)

    try:
        write_catalog(store, d_g, tick().astimezone(UTC))
        if not status["published"]:
            if store.exists(generation_key(generation)):
                meta = store_mod.get_json(store, generation_key(generation))
                engines = list(EngineSettings.from_env().engines)
                if meta.get("engines") != engines:
                    raise BuildRefused(
                        "engine_policy_mismatch",
                        f"generation {generation} records preset engines {meta.get('engines')!r}; "
                        f"PS_ENGINES requests {engines!r}; resume with the original policy",
                    )
            allowed, reason = publish_allowed(lake_mod.load_lake(store), d_g)
            status["gate"] = reason
            if not allowed:
                errors.append({"step": "publish", "error": reason})
                logger.error("generation %s not published: %s", generation, reason)
            else:
                _build_and_publish(store, generation, d_g, build, tick, status, errors)
        current = _current(store)
        if current is not None:
            status["pruned"] = prune_generations(store, current)
    except Exception as exc:
        errors.append({"step": "run", "error": _error_text(exc)})
        write_status()
        raise
    status["finished"] = tick().isoformat()
    write_status()
    cache_mod.evict(cache_dir=cache_mod.cache_dir_from_env())
    return status


def _build_and_publish(
    store: store_mod.Store,
    generation: str,
    d_g: date,
    build: BuildFn,
    tick: Clock,
    status: dict[str, Any],
    errors: list[dict[str, str]],
) -> None:
    """Write ``generation.json`` if absent, build the missing preset tensors, and switch the
    pointer only when every one of them exists."""
    if not store.exists(generation_key(generation)):
        store_mod.put_json(
            store, generation_key(generation), _generation_meta(generation, d_g, tick())
        )
    seconds, built, complete = _build_presets(store, generation, build, errors)
    status["preset_build_seconds"] = seconds
    status["preset_tensors_built"] = built
    if not complete:
        errors.append({"step": "publish", "error": "not every preset tensor exists; not published"})
        logger.error("generation %s is incomplete and was not published", generation)
        return
    if not store.exists(presets_key(generation)):
        body = presets_body(generation, d_g.isoformat(), store)
        store_mod.put_json(store, presets_key(generation), body)
    # Recorded before the switch: once the pointer moves, what it left is known.
    outgoing = {"current": generation, "previous": _current(store)}
    store_mod.put_json(store, PREVIOUS_KEY, outgoing)
    pointer = {"generation": generation, "published_at": tick().isoformat()}
    store_mod.put_json(store, CURRENT_KEY, pointer)
    status["published"] = True
    logger.info("published generation %s", generation)


def _now_from_env() -> datetime:
    """The run's start: the wall clock, or ``PS_FIXED_NOW`` (ISO, timezone-aware) offline."""
    fixed = os.environ.get(FIXED_NOW_ENV, "").strip()
    if not fixed:
        return datetime.now(UTC)
    moment = datetime.fromisoformat(fixed)
    if moment.tzinfo is None:
        raise ValueError(f"{FIXED_NOW_ENV} must carry a UTC offset")
    return moment


def main() -> int:
    """The container entry point: 0 when the run's generation is published, else 1 (a run the
    publish gate refused included)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        store = store_mod.store_from_env()
        now = _now_from_env()
        EngineSettings.from_env()  # every build of the run reads it: refused before the first
    except (store_mod.StoreConfigError, SettingsError, ValueError, OSError) as exc:
        print(f"nightly not run: {exc}", file=sys.stderr)
        return 2
    try:
        status = run(store=store, now=now)
    except Exception as exc:
        # Logged here, redacted: the interpreter's own traceback would print an error text,
        # and any credential in it, as it is.
        logger.error("nightly failed\n%s", redacted_traceback(exc))
        return 1
    return 0 if status["published"] else 1


if __name__ == "__main__":
    from portfoliosight.data.secrets import load_env

    load_env()
    raise SystemExit(main())
