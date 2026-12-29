# Private Ubuntu ARM64 deployment procedure

> Historical bootstrap plan for an earlier Mumbai ARM64 target. The current production host is Sydney, Ubuntu 26.04.1, Python 3.14.4 and x86_64. For current Windows-operated updates, use [AWS_OPERATOR.md](AWS_OPERATOR.md). Do not apply the ARM64 dependency list to the current host.

Service installation, enabling at boot, and starting are three distinct explicit operations. No command in this document has been run on AWS. Build the Windows transfer archive with `python -m tools.package_aws`; see `PACKAGE_MANIFEST.json` inside it for SHA-256 hashes of every included file.

## Prepare the instance

Use Ubuntu Server ARM64 on a t4g.small in Mumbai with a 20 GB gp3 volume only after checking account-specific cost and available capacity. Permit SSH from the owner's IP. Keep TCP 3000 closed in the security group. Install Python 3.12, python3-venv and SQLite. Create a dedicated system account named signaldesk and copy the source to /opt/signaldesk. Copy the locally built dist/ directory. Copy only required runtime databases and retained commodity evidence using a consistent backup. Ensure at least 2 GB remains free.

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip sqlite3
sudo useradd --system --home-dir /opt/signaldesk --shell /usr/sbin/nologin signaldesk
sudo chown -R signaldesk:signaldesk /opt/signaldesk
cd /opt/signaldesk
sudo -u signaldesk bash deploy/linux/install-dependencies.sh
sudo -u signaldesk python3 deploy/linux/disk-status.py
```

Put real credentials into /opt/signaldesk/.env using [.env.example](.env.example) as a template. Set ownership to signaldesk and permissions 600. Set runtime/operating-focus.json to `{"mode":"commodities_only"}`. Review Telegram destination and saved worker controls before any start.

## Install, then start

```bash
sudo cp /opt/signaldesk/deploy/linux/signaldesk.service /etc/systemd/system/
sudo systemctl daemon-reload
# Installation ends here. Neither start nor enable is implicit.
# When ready, explicitly start and optionally enable at boot:
sudo systemctl start signaldesk
sudo systemctl enable signaldesk
sudo systemctl status signaldesk
curl --fail http://127.0.0.1:3000/api/health
```

Open the private dashboard from the owner's machine with `ssh -L 3000:127.0.0.1:3000 ubuntu@SERVER`, then visit `http://127.0.0.1:3000/#commodities`. The SSH command requires the actual server address. Do not publish port 3000.

## Stop, backup, update and rollback

```bash
sudo systemctl stop signaldesk
sudo install -d -o signaldesk -g signaldesk -m 700 /opt/signaldesk-backups/DATE
sudo -u signaldesk python3 /opt/signaldesk/deploy/linux/backup.py /opt/signaldesk-backups/DATE
sudo -u signaldesk python3 /opt/signaldesk/deploy/linux/disk-status.py
sudo journalctl -u signaldesk --since '1 hour ago' --no-pager
```

For an update, stop first, back up SQLite, retain the prior code/dist tree, install new code and base dependencies, run offline tests, then explicitly start and inspect /api/health and source timestamps. To roll back, stop, restore the prior code/dist tree and the matching SQLite backup only when schema changes require it, then start explicitly. Never copy an open SQLite file without the backup API. Keep journal size bounded through journald configuration such as SystemMaxUse, after checking host policy. The service unit limits restart bursts and RSS, and systemd captures structured worker state from the health endpoint; detailed JSON worker and source records remain in SQLite.

To restore, stop the service, explicitly move each target database and its WAL/SHM files to a retained rollback directory, then run `sudo -u signaldesk python3 deploy/linux/restore.py /opt/signaldesk-backups/DATE`. The restore helper refuses to overwrite an existing database.

Automatic cleanup is limited to verified disposable caches after size and age review. Source evidence, delivery receipts, frozen assessments and SQLite databases are retained.

## Transfer the commodity-only archive

On Windows, while SignalDesk is stopped, run `python -m tools.package_aws`. The default result is `release/signaldesk-commodity-aws.zip`. Run `Get-FileHash release/signaldesk-commodity-aws.zip -Algorithm SHA256` and transfer it with `scp release/signaldesk-commodity-aws.zip ubuntu@SERVER:~/`. On Ubuntu, replace `EXPECTED_SHA256` with that hash and run:

```bash
echo 'EXPECTED_SHA256  signaldesk-commodity-aws.zip' | sha256sum -c -
sudo apt update
sudo apt install -y python3 python3-venv python3-pip sqlite3 unzip
sudo useradd --system --home-dir /opt/signaldesk --shell /usr/sbin/nologin signaldesk
mkdir -p ~/signaldesk-extract
unzip -q ~/signaldesk-commodity-aws.zip -d ~/signaldesk-extract
sudo install -d -o signaldesk -g signaldesk -m 700 /opt/signaldesk
sudo cp -a ~/signaldesk-extract/. /opt/signaldesk/
sudo chown -R signaldesk:signaldesk /opt/signaldesk
sudo -u signaldesk bash /opt/signaldesk/deploy/linux/install-dependencies.sh
sudo cp /opt/signaldesk/deploy/linux/signaldesk.service /etc/systemd/system/
sudo systemctl daemon-reload
# Installation is complete; service remains disabled and stopped.
```

Create `/opt/signaldesk/.env` separately from the archive, owned by `signaldesk:signaldesk` and mode `600`. Only after reviewing that private configuration, explicitly run `sudo systemctl start signaldesk`; optionally run `sudo systemctl enable signaldesk` to start on future boots. Keep `.env` private and outside the archive. The 9 GB equity research database is deliberately omitted, so its historical contents will not be available on the commodity host.
