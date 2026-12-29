# Private dashboard access — prepared, not activated

The FastAPI service remains bound to `127.0.0.1:3000` through `tools/run_live.py`; do not open port 3000 in the EC2 security group. [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) can proxy that local port over private tailnet HTTPS. Use **Serve**, not public Funnel. The [current Serve CLI](https://tailscale.com/docs/reference/tailscale-cli/serve) supports `--bg` to persist its configuration.

On a **future authorized** new host, after installing Tailscale from its official distribution and joining the restricted tailnet:

```bash
sudo tailscale up --advertise-tags=tag:signaldesk-prod
sudo tailscale serve --bg 3000
sudo tailscale serve status
sudo ss -lntp | grep '127.0.0.1:3000'
```

Set the tailnet access policy so only the owner's Windows and Android identities can reach the production device on HTTPS 443; grant the dedicated CI tag only the SSH/deploy path. [Tailscale grants](https://tailscale.com/docs/features/access-control/grants) support device/user and port restrictions. Recheck the effective policy before any deployment. Keep EC2 inbound security rules limited to the chosen private administrative route; never open 3000 publicly.

Install Tailscale on Windows and Android, sign in to the same approved tailnet, and open the `https://<production-device>.<tailnet>.ts.net` URL printed by `tailscale serve status`. The Tailscale daemon and systemd service survive reboot when enabled separately by the operator. Tailscale HTTPS requires the tailnet HTTPS certificate feature. The existing Windows `tools/aws-dashboard.ps1` SSH tunnel remains a fallback for private access.

Dashboard reads are restricted by tailnet access. Administrative HTTP writes require `SIGNALDESK_WRITE_TOKEN` as a bearer token. Cloud mode disables automatic loopback cookie issuance, because a reverse proxy can otherwise look local to FastAPI. Operating-mode changes additionally require authenticated SSH as the `signaldesk` OS user while the application service is stopped. Do not place admin tokens in browser URLs, Git, logs or public frontend assets.

No Tailscale account, ACL, Serve route, EC2 firewall rule, certificate or remote service was changed in this task. Windows/Android access, reboot recovery and private HTTPS remain unverified until an authorized deployment.
