# monitoring — optional host-level DERP check

**Status:** code and systemd units only. This directory is **opt-in** and is
**not enabled automatically**. No timer is enabled, started or installed by
anything in this repository, and no go-live checklist item is marked complete
by this work. Enabling the timer remains a host-level operator decision.

**Design:** [design/07-operations.md](../design/07-operations.md) §7.2.2
(DERP detection, 30 minute continuous threshold), §7.2.1 (alerts log) and
§7.4.5 (runbook: DERP stuck >30 min).

## What is here

| Path | Purpose |
|---|---|
| `scripts/check_derp.py` | Stdlib Python 3.10+ check of `tailscale status --json`; warns after 30 continuous minutes on a DERP relay. |
| `systemd/academic-derp.service` | Optional `Type=oneshot` user service running the check. |
| `systemd/academic-derp.timer` | Optional 5-minute timer for that service. |
| `systemd/derp-monitor.env.example` | Non-secret environment template (paths, threshold). |
| `tests/` | Hermetic pytest suite with a fake `tailscale` command; no network, root paths or secrets. |

## Safety / privacy

- **No secrets required.** The script reads no tokens, PINs, API keys,
  credentials or `.env` files. The only external command is the local
  `tailscale status --json` CLI; the script makes no network calls itself.
- The optional JSONL snapshot (`DERP_STATUS_LOG`) records only backend state,
  peer names, online flag, relay names and last-seen values — no secrets.
- The unit deliberately has **no `OnFailure=`**: exit `1` means *WARN
  (prolonged DERP)*, not CRIT. Do not wire it to the CRIT alert template.
- Continuous time is tracked in a small local state file. If checks are more
  than `DERP_MAX_GAP_MINUTES` apart, a new episode starts instead of assuming
  an unbounded outage.

## Behaviour

Each run:

1. Calls `tailscale status --json`.
2. Selects **online** peers with a non-empty `Relay` (a DERP relay).
3. Reads the state file. If a DERP episode is already in progress and the last
   check was recent, the original `derp_since` timestamp is kept; otherwise a
   new episode starts now. With no relayed peers, the timer is reset.
4. Exits `0` OK, `1` WARN (episode longer than `--warn-minutes`, default **30**,
   per design/07 §7.2.2), or `2` ERROR (tailscale missing, failed or invalid
   JSON). WARN/ERROR lines are appended to the alerts log.

Example output:

```text
WARN derp: DERP active 31.4m via derp1 (peers: laptop) > 30m
```

Periodic checks every 5 minutes mean a WARN appears within roughly 5 minutes
of crossing the threshold.

## Install (operator action only)

```bash
# 1. Put the script on PATH under the stable name used by the unit.
mkdir -p ~/.local/bin
ln -sfn "$PWD/monitoring/scripts/check_derp.py" ~/.local/bin/academic-derp-monitor

# 2. Optional settings — no secrets; absolute paths are required by systemd.
mkdir -p ~/.config/systemd/user
cp monitoring/systemd/academic-derp.{service,timer} ~/.config/systemd/user/
# Optionally merge monitoring/systemd/derp-monitor.env.example into
# ~/.config/academic-os/academic-os.env (the shared non-secret env file).

# 3. Reload, test manually, and only then decide whether to enable.
systemctl --user daemon-reload
systemctl --user start academic-derp.service
journalctl --user -u academic-derp -n 20

# 4. OPT-IN: nothing above enables the timer. To actually schedule it:
# systemctl --user enable --now academic-derp.timer
```

The unit assumes a checkout at `~/mffuk/os` (as the other host units do);
adjust `WorkingDirectory=` / `Documentation=` if yours differs. The timer uses
`OnUnitActiveSec=5m`; a drop-in can change the cadence. The threshold itself is
changed with `DERP_WARN_MINUTES` (or `--warn-minutes`), not by editing the unit.

Direct invocation from a checkout works too:

```bash
python3 monitoring/scripts/check_derp.py --help
python3 monitoring/scripts/check_derp.py --warn-minutes 30
```

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `TAILSCALE_BIN` | `tailscale` | Local CLI used for `status --json`. |
| `DERP_WARN_MINUTES` | `30` | Continuous DERP minutes before WARN. |
| `DERP_MAX_GAP_MINUTES` | `60` | Gap between checks that starts a new episode. |
| `DERP_STATE_FILE` | `~/.local/state/academic-os/derp-monitor-state.json` | Episode timestamp state. |
| `DERP_ALERTS_LOG` | `$ALERTS_LOG`, else `~/.local/state/academic-os/alerts.log` | WARN/ERROR lines. |
| `DERP_STATUS_LOG` | unset (disabled) | Optional JSONL snapshot of tailscale paths. |

## Runbook pointer

A WARN means remote access may be slower via DERP, not that local operation is
broken. Follow [design/07 §7.4.5](../design/07-operations.md) (check
`tailscale status` / `tailscale ping`, Wi-Fi vs wired, captive portal) before
considering any network change. The monitor itself never changes Tailscale or
firewall state.

## Tests

```bash
# From the repository root (stdlib + pytest only):
python3 -m pytest monitoring/tests -q
```

The suite injects a fake `tailscale` executable via `PATH`; no real Tailscale
command, network call, root path or secret is used.
