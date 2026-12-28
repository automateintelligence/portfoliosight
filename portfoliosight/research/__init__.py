"""Offline research code: the return-optimization experiment and the engine validation harness.

Nothing in `portfoliosight.engine`, `portfoliosight.api` or `portfoliosight.jobs` imports this
package; it reads frozen research snapshots and never a store, a provider or the QSE lake.
The one exception is `public_prices`, a public-source download for hand-run scripts.
"""
