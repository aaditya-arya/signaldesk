# Cloud storage policy

The new runtime begins empty and creates its own SQLite databases. Local historical archives are permanent and untouched. Never delete `runtime/` wholesale. In particular, learning records, verified observations, frozen assessments, source evidence, forecast revisions, outcomes, delivery receipts, configuration and secrets have no automatic deletion rule.

`tools/storage_housekeeping.py` implements a dry-run default (`python -m tools.storage_housekeeping`) and a narrowly scoped apply (`python -m tools.storage_housekeeping --apply`). The service calls it only once per day while operating intent is RUNNING. It can remove:

| Class | Initial age | Additional condition |
|---|---:|---|
| `runtime/disposable/temporary/` | 24 hours | File has adjacent `.done` JSON containing `downstream_complete: true` |
| `runtime/disposable/api-cache/` | 72 hours | Same completion marker |
| `runtime/disposable/inference-cache/` | 7 days | Same completion marker |
| `runtime/disposable/failed-downloads/` | 48 hours | Same completion marker |
| `runtime/logs/*.log` | 7 days | Direct log file only; receipts and database records excluded |

The deletion audit is append-only JSONL at `runtime/housekeeping-audit.jsonl`. Exact directories and completion markers are checked again immediately before deletion. Unknown files, active work and anything outside the whitelist remain. No legacy inference router database is classified as disposable. The old broad `junk_cleaner` is no longer called from the live maintenance loop.

The same module reports disk utilization and threshold flags (80% warning, 90% critical by default). Retention hours and thresholds can be set in `runtime/storage-policy.json`; unknown settings are rejected. It performs PASSIVE SQLite WAL checkpoints only; it never truncates an active WAL or runs a blocking full VACUUM. Its separate SQLite backup function uses the backup API, integrity checks, gzip and rotation **only within** `runtime/backups/auto/`; original backups are excluded. The service skips backup creation below 2 GiB free. Incremental vacuum is intentionally not automatic until the databases are configured and tested for `auto_vacuum=INCREMENTAL`; full vacuum requires operator downtime.

Applied daily housekeeping appends disk-use samples to `runtime/housekeeping-history.jsonl` and reports measured bytes/day only after at least two samples spanning one hour. A single snapshot is reported as insufficient history. The first production week should also review database and backup bytes manually. The offline workload benchmark records its temporary disk use, but it is not a 24/7 cloud growth measurement. Backups and evidence need a separate tested off-host copy before the 20 GB instance can be treated as a durable archive.
