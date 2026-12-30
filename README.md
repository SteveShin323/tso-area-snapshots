# Area supply/demand snapshots
Saves the public same-day plan, forecast and actual files of Japanese transmission operators every 30 minutes, with the fetch time.
Also saved every run: the curtailment outlook of the nine operators and the current month's national imbalance price.
Also every run: the OCCTO wide-area reserve forecast for today and tomorrow. Once a day from 18:15 JST: the same for two days ahead.
Once a day from 09:40 JST: the HJKS outage list, in full once a month and as the difference from the last full list on other days (`+` added or changed, `-` gone).
A file identical to the last saved one is not stored again; its log line gives the path of the earlier copy.
Once a day from 05:00 JST: supply by fuel, yesterday's final actual file and the imbalance price basis; on days 1 to 7 also last month's files. A failed daily file is tried again in the next run.
GitHub starts scheduled runs late or skips them, so one run keeps saving every 30 minutes for more than 5 hours. After its first save it queues the next run, which waits and takes over.
Period: from 2026-12-24, no end date. To stop, disable the `snapshot` workflow on the Actions tab and cancel the run in progress and any waiting run.

- `fetch.py`: one run. Files go to `raw/<date>/<HHMM>_<area>_<kind>.csv.gz`, one log line per file to `log/<date>.csv`.
- `plan_next` and `forecast_next`: Tokyo's next-day files, saved every run.
- Log status: `ok`, `empty` (a next-day file published with its header only), `not_yet` (before 02:00 JST the operator has not published the day's first actual file; not counted as a failure) or `error:<reason>`.
- `check.py`: lists half-hour slots with a missing or partial run.
- Sources: the operators' sites, imbalanceprices-cs.jp, OCCTO (web-kohyo.occto.or.jp; unedited CSV) and JEPX (hjks.jepx.or.jp; the daily difference files are derived from its list).
- The files belong to their publishers. See each operator's site for the terms and the latest version.
