# QSE state files, as each QSE version writes them

`old/` and `new/` each hold a lake run's `_adjusted_through.json` and `_corporate_actions_state.json`, written by QSE's own code. `tests/data/test_sync_lake.py` reads both.

- `old/`: QSE ed5789af, the commit the laptop's daily job ran on 2026-12-23. Every row key that version writes, including `repaired_sessions` (QSE #190).
- `new/`: QSE 024aeaa6 (PR #211) over the same lake. The `vouched_in_state` format (QSE #205): STB and NEWF flagged, VTI held by a conflict, FUNDX vouched in the state past its published date, and refused bars.

To regenerate, with detached QSE worktrees at the two commits:

```bash
QSE_PY=~/programming/quant-scenario-engine/.venv/bin/python
KEEP=1 PYTHONPATH=<qse at ed5789af> $QSE_PY make_old.py old
PYTHONPATH=<qse at 024aeaa6> $QSE_PY make_new.py old/work/lake new
rm -rf old/work
```

The time stamps change on each run; nothing else does.
