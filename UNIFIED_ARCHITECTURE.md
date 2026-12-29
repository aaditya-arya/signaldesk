# Unified cloud application — local implementation status

The same FastAPI process can select `equities_only`, `commodities_only`, `unified` or `stopped` via `runtime/operating-focus.json`. Process liveness and durable `RUNNING`/`STOPPED` collection intent are separate. A fresh package contains **no local operating-focus file or live-paper database**. Installation writes `stopped`; cloud database migration seeds STOPPED under `SIGNALDESK_CLOUD_BOOTSTRAP=1`. An already persisted production STOPPED intent is preserved.

| Mode | Equity collection/research | Commodity collection/outcomes | Shared delivery and supervision |
|---|---|---|---|
| `equities_only` | Enabled, one fast and one deep lane | Disabled | Enabled when intent/controls permit |
| `commodities_only` | Disabled | Enabled, including four MCX quotes and nine source feeds through two bounded news lanes | Enabled when intent/controls permit |
| `unified` | Enabled, one fast and one deep lane | Enabled concurrently | Enabled when intent/controls permit |
| `stopped` | Disabled | Disabled | No collection workers |

The product market schema (`product_state`, securities and market tables) initializes from code without the 9.4 GB equity archive. The commodity and live queue schemas initialize independently. `/api/health` reports `running`, `paused`, `disabled`, `degraded` or `failed`, along with mode, process state and required-worker liveness. `/api/live/status?compact=1` reports saved intent, controls, source state, queues, model availability, learning and storage measurements. The frontend has commodity, equity, news, intelligence, memory, learning, company and operations views. These views show only data actually acquired in the selected cloud environment.

**Fresh bootstrap:** `tools/package_unified.py` packages application Python, deployment helpers, production `dist`, dependency manifests, small research references and the dated 44 MB instrument master. It excludes local databases, operating controls, credentials, archives and model weights. `tools/verify_unified.py` validates every manifest hash and rejects unsafe paths. `deploy/linux/bootstrap-unified.py` extracts only to an empty target, writes stopped focus and does not install or start a service. `tools/cloud_mode.py` is the explicit OS-authenticated activation command and refuses to alter focus while the systemd service runs. No trading path is enabled by this work.

Future **new-host** installation sequence, only after the operator authorizes AWS access and supplies private configuration:

```powershell
python -m tools.package_unified
python -m tools.verify_unified release/signaldesk-unified-bootstrap.zip --sha256 <archive-sha256>
# Transfer the archive and deploy/linux/bootstrap-unified.py over pinned private SSH.
```

```bash
# On a new Ubuntu 26.04 x86_64 host; do not run against the existing installation.
sudo python3.14 /tmp/bootstrap-unified.py /tmp/signaldesk-unified-bootstrap.zip <archive-sha256> --target /opt/signaldesk
sudo -u signaldesk bash /opt/signaldesk/deploy/linux/install-dependencies.sh
# Install private /opt/signaldesk/.env as mode 0600, owned by signaldesk.
sudo install -o root -g root -m 0644 /opt/signaldesk/deploy/linux/signaldesk.service /etc/systemd/system/signaldesk.service
sudo systemctl daemon-reload
# Service remains stopped. After explicit activation approval:
sudo -u signaldesk bash -lc 'cd /opt/signaldesk && .venv/bin/python -m tools.cloud_mode --mode unified --intent RUNNING'
sudo systemctl enable --now signaldesk
```

The package does not contain credentials or historical export. Historical transfer needs a separate provenance review and import plan. The old EC2 instance is not a new empty target; this bootstrap refuses to overwrite it.

**Historical migration:** `tools/migrate_intelligence.py` opens the local EPC database read-only and exports a selected complete retrospective build into a new compact SQLite file. It retains event identity, source URL/hash, features, provisional outcomes and original DB/build provenance. The local export at `release/signaldesk-historical-knowledge.sqlite3` is **1,011,712 bytes / 162 records**, from source database SHA-256 `91963f55889fbc150add973cc850c0068abf0c81f8548711494e65de58ab3c2a`. Seven snapshot rows in that selected 169-row build lacked the required public timestamp or source URL and were excluded. It does **not** mark reconstructed cases as prospective or verified training labels. The originals remain untouched. This export was not transferred to AWS.

**Resource priorities:** live quote, official breaking feed and critical delivery loops are independent of the single equity deep research lane; commodity publisher feeds use a critical and a regular lane. Historical research remains conditional on no fresh pending work. Storage housekeeping is a separate hourly wakeup with a 24-hour due interval. These are bounded execution choices, not proof that the complete application fits within 2 GB on Ubuntu. Broker/provider calls and sustained load still require production evidence.

The active deep queue is capped at 1,000 and evidence-resolution queue at 200; overflow remains durably marked `deferred_capacity` and is promoted as slots open. No investigation is silently discarded by this capacity gate. Operational equity assessments and dated commodity ledger entries are copied into the compact research memory without promoting them to verified labels.

The verified local bootstrap archive is `release/signaldesk-unified-bootstrap.zip`: **3,683,923 bytes compressed**, **46,634,049 bytes unpacked**, 151 payload files, SHA-256 `9191ce2592d1bd63076ce4f52f81748b6b5a6baaf6e41d87a3d6f2cc3400af9c`. It contains no SQLite or local controls. `npm run build` completed offline. The focused isolated-dependency checks passed: **79 tests and 4 subtests**. Optional local NumPy classification now falls through to provider classification when the compact cloud dependency set omits NumPy. The existing Windows venv's optional `tokenizers` install lacks `huggingface-hub`; it is excluded from the cloud requirements and is not a cloud install check.

The offline fixture workload in `research/results/unified-cloud-2026-12-24/resource-benchmark.json` processed 2,500 equity and 250 commodity events with 1,000 queued jobs in 8.452 seconds, peaking at 45,596,672 bytes of process RSS and using no external API calls. This does not measure live collector/model load or prove the 2 GB host is sufficient.

**Current blockers:** no AWS deployment or runtime verification was performed; the current older EC2 deployment remains unchanged. A fresh cloud install must collect new observations and refresh equity market reference data. Optional DriftWatch 2.0 modules and their large archives are outside this minimal package, so cloud volume-shocker overlays may be unavailable. Historical feedback is research-only until independent validation. Tailscale and GitHub Actions are prepared but not activated.
