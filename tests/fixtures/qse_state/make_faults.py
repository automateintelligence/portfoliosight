# pyright: reportMissingImports=false
# Offline fixture generator, run against a QSE checkout (not the app, not a test).
"""Writes ``faults/``: the files QSE #252 leaves after ``repair_lake_raw_basis.py
--record-faults --apply`` over ``old/``'s lake: VTI, published before, gets two known faults in
its raw prices only (series ``raw``; one ``multiply`` on prices and volume, one ``add`` on
prices), so it leaves ``symbols`` and is published under ``adjusted_only``; STB gets a fault in
both series. Commands: README.md beside this file."""

import shutil
import sys
from pathlib import Path

from qse.data.raw_basis_repair import read_correction_list, record_known_faults
from qse.data.total_return_lake import LakeStore

lake = LakeStore(Path(sys.argv[1]))
out = Path(sys.argv[2])
faults = out / "faults.csv"
faults.write_text(
    "id,symbol,start_date,end_date,columns,kind,factor_or_amount,series\n"
    "VTI-1,VTI,2026-03-19,2026-03-20,close volume,multiply,2,raw\n"
    "VTI-2,VTI,2026-10-08,2026-10-08,close,add,0.5,raw\n"
    "STB-1,STB,2026-10-08,2026-10-08,close,multiply,10,both\n"
)
published_before = lake.adjusted_through(lake.load_book())["VTI"]
record_known_faults(lake.root, read_correction_list(faults))
faults.unlink()
book = lake.load_book()
assert "VTI" not in lake.adjusted_through(book)  # withheld by its open faults
assert lake.adjusted_only(book) == {"VTI": published_before}  # adj_close still checked
for name in ("_adjusted_through.json", "_corporate_actions_state.json"):
    shutil.copy(lake.root / name, out / name)
