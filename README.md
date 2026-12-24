# Area supply/demand snapshots
Saves the public same-day plan, forecast and actual files of Japanese transmission operators every 30 minutes, with the fetch time.
Also saved every run: the curtailment outlook of eight operators and the current month's national imbalance price.
Once a day from 05:00 JST: supply by fuel, yesterday's final actual file and the imbalance price basis; on days 1 to 7 also last month's files. A failed daily file is tried again in the next run.
Period: from 2026-12-24, no end date. To stop, disable the `snapshot` workflow on the Actions tab.

- `fetch.py`: one run. Files go to `raw/<date>/<HHMM>_<area>_<kind>.csv.gz`, one log line per file to `log/<date>.csv`.
- `check.py`: lists half-hour slots with a missing or partial run.
- The files belong to their publishers. See each operator's site for the terms and the latest version.
