# Area supply/demand snapshots
Saves the public same-day plan, forecast and actual files of Japanese transmission operators every 30 minutes, with the fetch time.
Also saved: the curtailment outlook of eight operators (every run), and once a day the generation by fuel and the national imbalance price and calculation basis.
Period: 2026-12-24 to 2027-01-07 14:00 JST; the workflow disables itself afterwards.

- `fetch.py`: one run. Files go to `raw/<date>/<HHMM>_<area>_<kind>.csv.gz`, one log line per file to `log/<date>.csv`.
- `check.py`: lists half-hour slots with a missing or partial run.
- The files belong to their publishers. See each operator's site for the terms and the latest version.
