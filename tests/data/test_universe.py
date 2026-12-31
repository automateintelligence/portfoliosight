"""Universe tiers, the nightly priority order and the presets (spec 5.2, Appendix A)."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from portfoliosight.data import universe

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "specs" / "2026-10-13-portfoliosight-demo-design.md"
STEP2 = ROOT / "data" / "holdings" / "holdings_guide2017_step2.csv"
QSE_CORE = ROOT / "data" / "universes" / "qse_core.txt"
QSE_PORTFOLIOSIGHT = ROOT / "data" / "universes" / "qse_portfoliosight.txt"
TSP_IDS = (
    "TSP-G TSP-F TSP-C TSP-S TSP-I TSP-LINC TSP-L2030 TSP-L2035 TSP-L2040 TSP-L2045 TSP-L2050 "
    "TSP-L2055 TSP-L2060 TSP-L2065 TSP-L2070 TSP-L2075"
).split()
# The 33 requested tickers: the 29 the site's request log holds (spec 2026-11-16 Appendix A), then
# the 4 the owner holds (2026-11-25). FCX, TSM, WMT and B are already on QSE's core list, WMT also
# a tier 1 preset stock.
REQUESTED = (
    "ASML ATLKY AZN BHP BUD CMWAY DB EADSY FCX FRCOY HSBC ISNPY LRLCY LVMUY LYG MTSUY MUFG NSRGY "
    "NVS RIO RY SAP SIEGY SPOT TM TSM UL UNCRY WMT B BNY IXN TW"
).split()
INCOME_MUTUAL_FUNDS = (
    "VBTLX VBMFX VBILX VBIRX VBLAX VSIGX VSCSX VTAPX VIPSX VWEHX VWINX FXNAX FTBFX FUAMX FIPDX "
    "SWAGX SWRSX DODIX PTTAX PTTRX PONAX MWTRX BCOIX LSBDX"
).split()


def _appendix_a_groups() -> dict[str, list[str]]:
    """The tier 2 groups exactly as spec Appendix A lists them."""
    text = SPEC.read_text(encoding="utf-8")
    block = text[text.index("US equity ETFs:") : text.index("TSP (from tsp.gov")]
    groups = {}
    for line in block.strip().splitlines():
        name, symbols = line.split(":", 1)
        groups[name.strip()] = symbols.split()
    return groups


def _file_symbols(path: Path) -> list[str]:
    return [symbol for symbol, _ in universe.parse_universe_lines(path.read_text(encoding="utf-8"))]


def _step2_symbols() -> list[str]:
    with STEP2.open(newline="") as handle:
        return [row["Symbol"] for row in csv.DictReader(handle)]


def test_tier1_starts_with_the_step2_funds_then_the_tsp_funds():
    tiers = universe.load_tiers()
    step2 = _step2_symbols()
    assert len(step2) == 23
    assert list(tiers.tier1[:39]) == step2 + TSP_IDS
    assert list(universe.TSP_FUNDS) == TSP_IDS
    assert universe.TSP_FUNDS["TSP-LINC"] == "L Income" and universe.TSP_FUNDS["TSP-G"] == "G Fund"


def test_tier2_is_appendix_a_with_income_tags():
    tiers = universe.load_tiers()
    groups = _appendix_a_groups()
    listed = [symbol for symbols in groups.values() for symbol in symbols]
    assert list(tiers.tier2) == listed
    assert len(set(listed)) == len(listed) == 317
    assert set(_step2_symbols()) <= set(tiers.tier2)
    assert len(INCOME_MUTUAL_FUNDS) == 24
    assert tiers.income == frozenset(groups["Bond ETFs"]) | frozenset(INCOME_MUTUAL_FUNDS)
    assert "VTI" not in tiers.income and "SGOV" in tiers.income and "VBTLX" in tiers.income


def test_tier3_is_the_qse_core_list_then_the_qse_portfoliosight_list():
    tiers = universe.load_tiers()
    core, added = _file_symbols(QSE_CORE), _file_symbols(QSE_PORTFOLIOSIGHT)
    assert len(core) == 1038 and len(added) == 633 == len(set(added))
    header = QSE_PORTFOLIOSIGHT.read_text(encoding="utf-8").splitlines()[0]
    assert re.search(r"\(633 symbols\)\.$", header), header  # the header counts what the file holds
    assert not set(core) & set(added)
    # Every requested ticker is on one of QSE's lists now, so none is left for the third file.
    asked = [s for s in REQUESTED if s not in core and s not in added]
    assert asked == []
    assert list(tiers.tier3) == core + added + asked
    overlap = set(tiers.tier3) & set(tiers.tier2)
    assert len(tiers.tier3_only()) == 1038 + 633 + 0 - len(overlap)
    assert not set(tiers.tier3_only()) & set(tiers.tier2)
    assert {"VTI", "SGOV", "AGG", "IWB"} <= overlap  # IWB is in the added list and in tier 2
    assert list(tiers.tier3_only()[-3:]) == ["XRAY", "YETI", "ZION"]  # the end of QSE's list


def test_every_wanted_symbol_is_on_a_qse_list():
    """QSE's lake fetches only what its two lists name, so a wanted symbol on neither list has no
    prices (spec 2026-11-16 section 4)."""
    tiers = universe.load_tiers()
    on_a_qse_list = set(_file_symbols(QSE_CORE)) | set(_file_symbols(QSE_PORTFOLIOSIGHT))
    wanted = {*tiers.tier1, *tiers.tier2, *tiers.requested}
    checked = {s for s in wanted if not universe.is_tsp(s) and s not in tiers.notes}
    assert "VTSAX" in checked and "NSRGY" in checked and "FIENX" not in checked
    assert sorted(checked - on_a_qse_list) == []


def test_the_starter_slice_stays_inside_the_qse_core_list():
    tiers = universe.load_tiers()
    core, added = _file_symbols(QSE_CORE), _file_symbols(QSE_PORTFOLIOSIGHT)
    tier2, tier1 = set(tiers.tier2), set(tiers.tier1)
    core_only = [s for s in core if s not in tier2]
    added_only = [s for s in added if s not in tier2]
    asked_only = [s for s in REQUESTED if s not in core and s not in added and s not in tier2]
    assert universe.priority_order("starter", tiers, only_tiers=(3,)) == core_only[:130]
    assert not set(added_only + asked_only) & set(universe.priority_order("starter", tiers))
    # Power walks them last, but for the preset stocks tier 1 already holds; the walk itself
    # spends nothing on a symbol the lake keeps.
    power = universe.priority_order("power", tiers, only_tiers=(3,))
    assert power == [s for s in core_only + added_only + asked_only if s not in tier1]


def test_priority_order_starter_and_power():
    tiers = universe.load_tiers()
    starter = universe.priority_order("starter", tiers)
    power = universe.priority_order("power", tiers)
    assert len(starter) == len(set(starter)) and len(power) == len(set(power))

    n1 = len(tiers.tier1)
    assert starter[:n1] == list(tiers.tier1)
    tier1 = set(tiers.tier1)
    income = [s for s in tiers.tier2 if s in tiers.income and s not in tier1]
    rest = [s for s in tiers.tier2 if s not in tiers.income and s not in tier1]
    assert starter[n1 : n1 + len(income)] == income
    assert starter[n1 + len(income) : n1 + len(income) + len(rest)] == rest
    slice_ = starter[n1 + len(income) + len(rest) :]
    assert slice_ == list(tiers.tier3_only()[:130]) and len(slice_) == 130
    assert power[: len(starter) - 130] == starter[:-130]
    assert power[len(starter) - 130 :] == [s for s in tiers.tier3_only() if s not in tier1]
    # Provider symbols kept current on Starter: tiers 1 and 2 (317 plus the 8 preset stocks)
    # stay inside the 450 unique-symbols budget; the tier 3 slice takes what is left.
    provider = [s for s in starter if not universe.is_tsp(s)]
    assert len(provider) == 317 + 8 + 130
    assert len(provider) - 130 <= 450


def test_priority_order_can_be_limited_to_tiers():
    tiers = universe.load_tiers()
    assert universe.priority_order("starter", tiers, only_tiers=(1,)) == list(tiers.tier1)
    only3 = universe.priority_order("starter", tiers, only_tiers=(3,))
    assert only3 == list(tiers.tier3_only()[:130])
    only2 = universe.priority_order("starter", tiers, only_tiers=(2,))
    assert set(only2) == set(tiers.tier2) - set(tiers.tier1)


def test_symbol_info_takes_the_lowest_tier():
    info = universe.load_tiers().info()
    assert info["VTI"] == universe.SymbolInfo("VTI", 1, False, None)
    assert info["BND"].tier == 1 and info["BND"].income is True
    assert info["SGOV"] == universe.SymbolInfo("SGOV", 2, True, None)
    assert info["TSP-G"] == universe.SymbolInfo("TSP-G", 1, False, "tsp")
    assert info["A"] == universe.SymbolInfo("A", 3, False, "stock")
    assert info["ZION"] == universe.SymbolInfo("ZION", 3, False, "stock")  # the added list
    assert info["IWB"].tier == 2  # in both: the lowest tier wins
    assert info["EFA"] == universe.SymbolInfo("EFA", 1, False, None)
    assert info["FIENX"] == universe.SymbolInfo("FIENX", 2, False, None, "converted to an ETF")
    assert info["VFSVX"] == universe.SymbolInfo("VFSVX", 2, False, None, "no longer priced")
    assert sorted(s for s, known in info.items() if known.note) == ["FIENX", "VFSVX"]


def test_universe_lines_parse_comments_tags_and_case():
    text = "# group\nvti\nBND,income  # bond\n\n  sgov , INCOME\n"
    assert universe.parse_universe_lines(text) == [("VTI", False), ("BND", True), ("SGOV", True)]
    with pytest.raises(ValueError, match="unknown tag"):
        universe.parse_universe_lines("VTI,growth\n")


def test_duplicate_symbols_are_refused(tmp_path):
    base = tmp_path / "data" / "universes"
    base.mkdir(parents=True)
    (tmp_path / "data" / "h.csv").write_text("Account,Symbol,Description,Qty,Price\nx,VTI,d,1,1\n")
    (base / "t2.txt").write_text("VTI\nVTI\n")
    (base / "t3.txt").write_text("A\n")
    (base / "tiers.json").write_text(
        '{"tiers": [{"tier": 1, "holdings": "data/h.csv"}, '
        '{"tier": 2, "file": "data/universes/t2.txt"}, '
        '{"tier": 3, "file": "data/universes/t3.txt"}]}'
    )
    with pytest.raises(ValueError, match="duplicate symbol VTI"):
        universe.load_tiers(base / "tiers.json")
    (base / "tiers.json").write_text('{"tiers": [{"tier": 1, "holdings": "data/h.csv"}]}')
    with pytest.raises(ValueError, match="tiers 1, 2 and 3"):
        universe.load_tiers(base / "tiers.json")


def _universe_config(tmp_path, tier3: dict, **files: str) -> Path:
    """A tiers.json under ``tmp_path`` whose tier 3 entry is ``tier3`` and whose files are given."""
    base = tmp_path / "data" / "universes"
    base.mkdir(parents=True)
    (tmp_path / "data" / "h.csv").write_text("Account,Symbol,Description,Qty,Price\nx,VTI,d,1,1\n")
    (base / "t2.txt").write_text("VTI\nBND,income\n")
    for name, text in files.items():
        (base / f"{name}.txt").write_text(text)
    config = {
        "tiers": [
            {"tier": 1, "holdings": "data/h.csv"},
            {"tier": 2, "file": "data/universes/t2.txt"},
            {"tier": 3, **tier3},
        ]
    }
    (base / "tiers.json").write_text(json.dumps(config))
    return base / "tiers.json"


def test_a_tier_takes_one_file_or_a_list_of_files(tmp_path):
    one = _universe_config(tmp_path / "one", {"file": "data/universes/a.txt"}, a="A\nB\n")
    assert universe.load_tiers(one).tier3 == ("A", "B")
    many = _universe_config(
        tmp_path / "many", {"files": ["data/universes/a.txt"], "starter_slice": 7}, a="A\nB\n"
    )
    loaded = universe.load_tiers(many)
    assert loaded.tier3 == ("A", "B") and loaded.starter_slice == 7


def test_tier3_files_are_joined_in_order_without_duplicates(tmp_path):
    path = _universe_config(
        tmp_path,
        {"files": ["data/universes/a.txt", "data/universes/b.txt"]},
        a="A\nVTI\nB,income\n",
        b="C\nA\nD\nB\n",
    )
    tiers = universe.load_tiers(path)
    assert tiers.tier3 == ("A", "VTI", "B", "C", "D")  # the first file's place wins
    assert tiers.tier3_only() == ("A", "B", "C", "D")  # tier 2's VTI stays out
    assert tiers.income == frozenset({"BND", "B"})
    info = tiers.info()
    assert info["VTI"].tier == 1 and info["D"] == universe.SymbolInfo("D", 3, False, "stock")


def test_a_duplicate_inside_one_tier3_file_is_still_refused(tmp_path):
    path = _universe_config(
        tmp_path,
        {"files": ["data/universes/a.txt", "data/universes/b.txt"]},
        a="A\n",
        b="C\nC\n",
    )
    with pytest.raises(ValueError, match=r"b\.txt: duplicate symbol C"):
        universe.load_tiers(path)


@pytest.mark.parametrize(
    "tier3",
    [
        {},
        {"files": []},
        {"files": "data/universes/a.txt"},
        {"file": "data/universes/a.txt", "files": ["data/universes/a.txt"]},
    ],
)
def test_a_tier_needs_exactly_one_of_file_and_files(tmp_path, tier3):
    path = _universe_config(tmp_path, tier3, a="A\n")
    with pytest.raises(ValueError, match=r"tier 3 .*'file' or .*'files'"):
        universe.load_tiers(path)


RESEARCH_FUNDS = "SPY IWM IWD EFA EEM IYR TLT IEF SHY LQD VIPSX".split()
RESEARCH_STOCKS = "GE MSFT XOM PFE C WMT AIG INTC".split()


def test_presets_match_appendix_a():
    presets = {preset.id: preset for preset in universe.load_presets()}
    assert list(presets) == ["guide2017", "tsp", "research2003"]
    guide, tsp, research = presets["guide2017"], presets["tsp"], presets["research2003"]
    assert guide.name == "Example Portfolio"
    assert list(guide.funds) == _step2_symbols()
    assert guide.allocation is not None and guide.allocation_unit == "$"
    assert guide.allocation["VTI"] == 10840.0 and guide.allocation["EFA"] == 0.0
    assert "FIENX" not in guide.funds
    assert sum(1 for amount in guide.allocation.values() if amount > 0) == 18
    assert sum(1 for amount in guide.allocation.values() if amount == 0) == 5
    assert tsp.name == "TSP (G, F, C, S, I)"
    assert list(tsp.funds) == ["TSP-G", "TSP-F", "TSP-C", "TSP-S", "TSP-I"]
    # the owner's choice PS-UI-Q21: the mix of the L 2050 fund, which changes every quarter
    assert tsp.allocation is not None and tsp.allocation_unit == "%"
    assert list(tsp.allocation) == list(tsp.funds)
    assert tsp.allocation_note is not None and "TSP L 2050 fund as of" in tsp.allocation_note
    assert guide.caps == {} and tsp.caps == {}
    spec = SPEC.read_text(encoding="utf-8")
    for preset in (guide, tsp, research):
        assert re.search(re.escape(f'"{preset.name}"'), spec), preset.name


def test_research2003_is_the_long_history_menu_with_its_limits_and_an_equal_mix():
    research = {preset.id: preset for preset in universe.load_presets()}["research2003"]
    assert research.name == "Example Portfolio 2"
    assert list(research.funds) == RESEARCH_FUNDS + RESEARCH_STOCKS and len(research.funds) == 19
    # each fund at most 40%, each stock at most 10%, no minimum anywhere
    assert research.caps == {
        **{fund: {"min": None, "max": 0.4} for fund in RESEARCH_FUNDS},
        **{stock: {"min": None, "max": 0.1} for stock in RESEARCH_STOCKS},
    }
    # an equal mix in percent: hundredths that add up to exactly 100.00, the page's own rule
    assert research.allocation_unit == "%" and research.allocation is not None
    amounts = research.allocation
    assert list(amounts) == list(research.funds)
    assert sorted(set(amounts.values())) == [5.26, 5.27]
    assert [fund for fund, amount in amounts.items() if amount == 5.27] == list(research.funds[:6])
    assert round(sum(amounts.values()) * 100) == 10000


def test_tier1_holds_every_preset_fund_after_the_step2_and_tsp_funds():
    tiers = universe.load_tiers()
    funds = [fund for preset in universe.load_presets() for fund in preset.funds]
    assert set(funds) <= set(tiers.tier1) and len(set(tiers.tier1)) == len(tiers.tier1)
    research_tier2 = [fund for fund in RESEARCH_FUNDS if fund not in ("EFA", "LQD")]
    assert list(tiers.tier1) == _step2_symbols() + TSP_IDS + research_tier2 + RESEARCH_STOCKS
    # the lower tiers' walk leaves them to tier 1
    lower = universe.priority_order("power", tiers, only_tiers=(2, 3))
    assert not set(funds) & set(lower)
    # a preset stock is still a stock and a tier 2 bond fund keeps its income tag
    info = tiers.info()
    assert info["GE"] == universe.SymbolInfo("GE", 1, False, "stock")
    assert info["TLT"] == universe.SymbolInfo("TLT", 1, True, None)


def test_tier1_adds_the_named_presets_funds_in_order_without_repeats(tmp_path):
    path = _universe_config(tmp_path, {"file": "data/universes/a.txt"}, a="A\nB\n")
    config = json.loads(path.read_text())
    config["tiers"][0]["presets"] = "data/presets.json"
    path.write_text(json.dumps(config))
    _presets_file(
        tmp_path,
        _preset(id="p1", funds=["BND", "VTI", "B", "NEW"]),
        _preset(id="p2", funds=["NEW", "A", "TSP-G"]),
    )
    tiers = universe.load_tiers(path)
    assert tiers.tier1 == ("VTI", "BND", "B", "NEW", "A", "TSP-G")
    info = tiers.info()
    assert info["B"] == universe.SymbolInfo("B", 1, False, "stock")
    assert info["BND"] == universe.SymbolInfo("BND", 1, True, None)
    assert info["NEW"] == universe.SymbolInfo("NEW", 1, False, None)
    assert info["TSP-G"] == universe.SymbolInfo("TSP-G", 1, False, "tsp")
    assert universe.priority_order("power", tiers, only_tiers=(2, 3)) == []


def _presets_file(tmp_path, *presets, holdings: bool = False):
    (tmp_path / "data").mkdir(exist_ok=True)
    if holdings:
        (tmp_path / "data" / "h.csv").write_text(
            "Account,Symbol,Description,Qty,Price\nx,VTI,d,2,3\nx,BND,d,1,1\n"
        )
    path = tmp_path / "data" / "presets.json"
    path.write_text(json.dumps({"presets": list(presets)}))
    return path


def _preset(**changes):
    base = {"id": "p", "name": "P", "funds": ["VTI", "BND", "AGG"], "allocation": None}
    return {**base, **changes}


def test_declared_caps_are_read_as_fractions_with_a_missing_bound_left_to_the_default(tmp_path):
    path = _presets_file(
        tmp_path, _preset(caps={"vti": {"max": 0.5}, "BND": {"min": 0.1, "max": 1}, "AGG": {}})
    )
    (preset,) = universe.load_presets(path)
    assert preset.caps == {
        "VTI": {"min": None, "max": 0.5},
        "BND": {"min": 0.1, "max": 1.0},
        "AGG": {"min": None, "max": None},
    }
    assert isinstance(preset.caps["BND"]["max"], float)  # the API reads a bound as a float


@pytest.mark.parametrize(
    ("caps", "message"),
    [
        ([], "caps must be an object"),
        ({"XYZ": {"max": 0.5}}, "XYZ"),
        ({"VTI": 0.5}, "VTI"),
        ({"VTI": {"cap": 0.5}}, "cap"),
        ({"VTI": {"max": 1.5}}, "VTI"),
        ({"VTI": {"min": -0.1}}, "VTI"),
        ({"VTI": {"max": "40%"}}, "VTI"),
        ({"VTI": {"max": True}}, "VTI"),
        ({"VTI": {"min": 0.6, "max": 0.5}}, "VTI"),
        ({"VTI": {"max": 0.2}, "BND": {"max": 0.2}, "AGG": {"max": 0.2}}, "maximums"),
        ({"VTI": {"min": 0.6}, "BND": {"min": 0.6}}, "minimums"),
    ],
)
def test_declared_caps_that_the_engine_would_refuse_are_refused_when_the_file_is_read(
    tmp_path, caps, message
):
    path = _presets_file(tmp_path, _preset(caps=caps))
    with pytest.raises(ValueError, match=message):
        universe.load_presets(path)


def test_an_allocation_written_in_the_file_needs_a_unit_and_an_amount_for_every_fund(tmp_path):
    amounts = {"VTI": 50.0, "BND": 30.0, "AGG": 20.0}
    (preset,) = universe.load_presets(
        _presets_file(tmp_path, _preset(allocation=amounts, allocation_unit="%"))
    )
    assert preset.allocation == amounts and preset.allocation_unit == "%"
    in_dollars = _preset(allocation={"VTI": 5, "BND": 3, "AGG": 0}, allocation_unit="$")
    (dollars,) = universe.load_presets(_presets_file(tmp_path, in_dollars))
    assert dollars.allocation == {"VTI": 5.0, "BND": 3.0, "AGG": 0.0}
    assert dollars.allocation_unit == "$"
    bad = [
        (_preset(allocation=amounts), "allocation_unit"),
        (_preset(allocation=amounts, allocation_unit="shares"), "allocation_unit"),
        (_preset(allocation={"VTI": 50.0, "BND": 50.0}, allocation_unit="%"), "AGG"),
        (_preset(allocation={**amounts, "XYZ": 1.0}, allocation_unit="%"), "XYZ"),
        (_preset(allocation={**amounts, "AGG": -20.0}, allocation_unit="%"), "AGG"),
        (_preset(allocation={**amounts, "AGG": "20"}, allocation_unit="%"), "AGG"),
        (_preset(allocation={"VTI": 0, "BND": 0, "AGG": 0}, allocation_unit="$"), "nothing"),
        (_preset(allocation={"VTI": 50.0, "BND": 30.0, "AGG": 19.9}, allocation_unit="%"), "100"),
        (_preset(allocation=amounts, allocation_unit="%", allocation_source="data/h.csv"), "both"),
    ]
    for item, message in bad:
        with pytest.raises(ValueError, match=message):
            universe.load_presets(_presets_file(tmp_path, item, holdings=True))


def test_percent_amounts_may_miss_100_by_the_page_s_tolerance_and_no_more(tmp_path):
    for total_gap, accepted in ((0.05, True), (-0.05, True), (0.06, False)):
        amounts = {"VTI": 50.0, "BND": 30.0, "AGG": 20.0 + total_gap}
        path = _presets_file(tmp_path, _preset(allocation=amounts, allocation_unit="%"))
        if accepted:
            assert universe.load_presets(path)[0].allocation == amounts
        else:
            with pytest.raises(ValueError, match="100"):
                universe.load_presets(path)


def test_preset_fund_missing_from_holdings_is_refused(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "h.csv").write_text("Account,Symbol,Description,Qty,Price\nx,VTI,d,2,3\n")
    presets = tmp_path / "data" / "presets.json"
    presets.write_text(
        '{"presets": [{"id": "p", "name": "P", "funds": ["VTI", "BND"], '
        '"allocation_source": "data/h.csv"}]}'
    )
    with pytest.raises(ValueError, match="BND"):
        universe.load_presets(presets)


def test_every_wanted_fund_has_a_real_name_and_a_kind():
    tiers = universe.load_tiers()
    funds = universe.load_funds()
    assert len(REQUESTED) == len(set(REQUESTED)) == 33
    listed = {s for s in (*tiers.tier1, *tiers.tier2) if not universe.is_tsp(s)}
    assert len(listed) == 325 and "FIENX" in listed
    wanted = listed | set(REQUESTED)
    assert set(funds) == wanted and len(funds) == 357  # WMT is in both groups
    for symbol, meta in funds.items():
        assert meta.name.strip() and meta.name.strip() != symbol, symbol
    assert Counter(meta.kind for meta in funds.values()) == {
        "etf": 193,
        "mutual_fund": 125,
        "stock": 39,
    }
    for symbol in tiers.tier2:  # spec Appendix A: all 125 mutual funds, and no ETF, end in X
        five_letters_ending_in_x = re.fullmatch(r"[A-Z]{4}X", symbol) is not None
        assert (funds[symbol].kind == "mutual_fund") is five_letters_ending_in_x, symbol
    outside_tier2 = [s for s in funds if s not in tiers.tier2]
    assert len(outside_tier2) == 40  # 8 preset stocks and 32 requested tickers, IXN among them
    assert Counter(funds[s].kind for s in outside_tier2) == {"stock": 39, "etf": 1}
    assert funds["IXN"].kind == "etf"
    assert {"AIG", "C", "GE", "INTC", "MSFT", "PFE", "WMT", "XOM"} <= set(outside_tier2)


def test_funds_file_refuses_a_bad_kind_and_a_missing_name(tmp_path):
    path = tmp_path / "funds.json"

    def write(document) -> None:
        path.write_text(json.dumps(document), encoding="utf-8")

    write({"VTI": {"name": "Vanguard Total Stock Market ETF", "kind": "etf"}})
    assert universe.load_funds(path) == {
        "VTI": universe.FundMeta("Vanguard Total Stock Market ETF", "etf")
    }
    for kind in ("fund", "tsp", ""):
        write({"VTI": {"name": "Vanguard Total Stock Market ETF", "kind": kind}})
        with pytest.raises(ValueError, match="VTI.*kind"):
            universe.load_funds(path)
    for name in ("VTI", "  VTI ", "", "   "):
        write({"VTI": {"name": name, "kind": "etf"}})
        with pytest.raises(ValueError, match="VTI.*name"):
            universe.load_funds(path)
    write({"VTI": {"kind": "etf"}})
    with pytest.raises(ValueError, match="VTI"):
        universe.load_funds(path)
    write(["VTI"])
    with pytest.raises(ValueError, match="object"):
        universe.load_funds(path)


def test_funds_file_refuses_two_entries_for_one_symbol(tmp_path):
    path = tmp_path / "funds.json"
    path.write_text(
        json.dumps(
            {
                "VTI": {"name": "Vanguard Total Stock Market ETF", "kind": "etf"},
                "vti": {"name": "Another Fund", "kind": "stock"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="VTI.*twice"):
        universe.load_funds(path)


def test_a_requested_ticker_is_a_tier_3_stock():
    info = universe.load_tiers().info()
    assert info["NSRGY"].tier == 3
    assert info["NSRGY"].kind == "stock"
    assert info["NSRGY"].requested is True
    assert info["ZION"].requested is False and info["VTI"].requested is False


def test_a_requested_ticker_already_listed_keeps_its_place():
    tiers = universe.load_tiers()
    info = tiers.info()
    assert list(tiers.requested) == REQUESTED  # the file's order
    assert info["WMT"].tier == 1 and info["WMT"].requested is False  # a preset stock
    assert info["FCX"].tier == 3 and info["TSM"].tier == 3  # on QSE's core list already
    for symbol in ("FCX", "TSM", "WMT", "B"):
        assert list(tiers.tier3).count(symbol) == 1
        assert symbol in _file_symbols(QSE_CORE)
    core, added = _file_symbols(QSE_CORE), _file_symbols(QSE_PORTFOLIOSIGHT)
    for symbol in REQUESTED:  # on QSE's second list too: listed once, in the place QSE's list gives
        assert list(tiers.tier3).count(symbol) == 1
        assert symbol in core or symbol in added
    qse_end = len(core) + len(added)
    assert list(tiers.tier3[qse_end:]) == [s for s in REQUESTED if s not in core and s not in added]
    assert len(tiers.requested) == 33
    assert len(tiers.tier3) == 1038 + 633


def test_requested_file_is_the_third_tier_3_file_and_is_named_in_tiers_json(tmp_path):
    config = json.loads((ROOT / "data" / "universes" / "tiers.json").read_text(encoding="utf-8"))
    tier3 = next(item for item in config["tiers"] if item["tier"] == 3)
    assert tier3["files"][-1] == tier3["requested"] == "data/universes/requested.txt"
    assert len(tier3["files"]) == 3
    # The key must name one of the tier's files, or the list is refused.
    stray = json.loads(json.dumps(config))
    stray["tiers"][2]["requested"] = "data/universes/elsewhere.txt"
    (tmp_path / "data" / "universes").mkdir(parents=True)
    path = tmp_path / "data" / "universes" / "tiers.json"
    path.write_text(json.dumps(stray), encoding="utf-8")
    with pytest.raises(ValueError, match="requested"):
        universe.load_tiers(path)
