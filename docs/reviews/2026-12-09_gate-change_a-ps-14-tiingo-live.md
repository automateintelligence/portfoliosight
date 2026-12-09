# Gate change: A-PS-14 (Tiingo live and the recorded limits) is retired

Date: 2026-12-09. For the owner and the coordinator.

Instruction (the owner, decision board PS-Div-Q2 = D3, answer a, 2026-12-09): change the frozen
checks that pin the old rules to the single-source rules, each in its own commit with a one-page
note; "keeping every leg that still describes live behavior". This note covers A-PS-14 only.

## Why

A-PS-14 was the live check of the Tiingo path (kind `example`, needs the real key and the
network): against the real API the adapter returns at least 250 rows with `close, adjClose,
divCash, splitFactor` for VTI and for VBIAX, and the limits recorded by
`download --mode measure-limits` sit in `meta/provider_limits.json` with seven keys.

The single price source spec (`docs/specs/2026-11-16-single-price-source-design.md` section 1
decision 2 "No Tiingo purchase; Tiingo stops being a source", section 9 P5; plan D3 table) retires
the adapter, the limits probe and the key. P5.1 removes `portfoliosight/data/providers/tiingo.py`,
`portfoliosight/data/limits.py` and the Tiingo part of `portfoliosight/data/download.py`.

## Every leg, and what became of it

| A-PS-14 leg | Describes live behavior after P5? | Result |
|---|---|---|
| VTI: at least 250 rows, four columns non-null, dates tz-naive and strictly increasing, live | no: nothing calls Tiingo | retired |
| VBIAX: the same, with a `divCash > 0` row dated 2025-12, live | no | retired. The recorded VBIAX fixture, with its December 2025 distribution, stays in A-PS-02 |
| `meta/provider_limits.json` has seven keys, `provider` `tiingo`, `measured_on` in range, `method` `probe` or `documented`, no key in the file | no: nothing writes or reads it | retired |
| must-not: a frame missing a column; a limits file with `tier` empty | no | retired |

No leg is kept. The manifest entry, the test file
(`test_a_ps_14_tiingo_live_and_measure_limits.py`, deleted) and the `.frozen` entry are removed.
The assertions source keeps a "retired" stub under the same id (the id is not reused), and its
note on the Tiingo plan tier says the point is moot. `INTERFACES.md`: the assertion count 67
becomes 66, the Providers bullet names only the TSP provider, and the "repeat safety" bullet for
A-PS-14 (two Tiingo requests per run) is removed. This is the last check that pinned
`TiingoProvider`, so the Providers bullet is edited here, as A-PS-02's note said.

## Not changed

- No stored data. `meta/provider_limits.json` stays in R2; nothing reads or writes it after P5.1
  and nothing deletes it.
- The TSP provider pin in `INTERFACES.md`, and A-PS-09 (TSP header).
- Every other check.

Result: `conductor gate lint`: ok. `conductor gate verify` no longer lists A-PS-14; the drift it
already reported for other ids is unchanged.
