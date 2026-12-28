# Troubleshooting

Start with the diagnostics download, which answers most questions in one file. On the integration card, click the three-dot menu and choose **Download diagnostics**. The file is sanitized automatically: passwords, tokens, MAC addresses, phone numbers, and SSIDs are masked.

## Setup fails

### "Unable to reach the router" (`cannot_connect`)

The integration could not open a connection to the address you entered.

1. Open `http://<router-address>` in a browser from the Home Assistant host. If the router's login page does not load, the problem is network-level, not the integration.
2. Confirm the address includes the scheme. Use `http://192.168.8.1`, not `192.168.8.1`.
3. Check that Home Assistant is on a network the router serves. A router in its default state is at `192.168.8.1`; if your Home Assistant host is on `192.168.1.x`, it cannot reach that address.
4. Check the router's firewall. Some GL.iNet models restrict local admin access to specific interfaces; the **WAN access** and firewall pages control this.

### "The password was rejected" (`invalid_auth`)

The integration reached the router, but the `root` password was refused.

1. Log in to the router's web UI with the same password. If that fails, the password is wrong, or the router has been reset.
2. Check for a leading or trailing space. Copy-pasting from a password manager sometimes brings one along.
3. If the password changed recently, Home Assistant should show a reauthentication prompt. If it does not, reload the integration entry.

### "Something went wrong while validating settings" (`unknown`)

An unexpected exception occurred. Look in **Settings → System → Logs** for `glinet_router` entries at the moment of setup. The traceback identifies the failing API call.

### "This GL.iNet router is already set up"

An entry with the same MAC address already exists. Either remove the existing entry, or use **Reconfigure** on it if you only want to change the address or password.

## Entities are unavailable

Unavailable entities mean the coordinator's last refresh failed.

1. Check the router is powered and reachable.
2. Look for a single `GL.iNet router ... did not respond` message in the logs. The integration logs the first failure and the recovery, not every poll in between.
3. If the router is reachable but entities stay unavailable, download diagnostics and check the `hub_state` section for the last error.

Entities recover on the next successful poll. Nothing needs restarting.

## Entities are missing

Entities are only created for features that are enabled and that the router reports.

1. Open **Configure** on the integration entry and check **Enabled features**. A feature that is not selected creates no entities and registers no services.
2. Some diagnostics are disabled by default to keep history small. Enable them in the entity settings (**Settings → Devices & services → Entities**, filter by the router, then enable).
3. Cellular entities follow what the modem reports. A modem with only an LTE serving cell produces only the 4G sensors. A modem that has not registered yet produces none.
4. Check the [capability matrix](./supported-devices.md) for your model.

## Actions fail

Since v1.6.9 a failed action raises an error instead of failing silently. The message names the action and the reason.

| Message | Meaning | Fix |
| --- | --- | --- |
| `did not respond while trying to ...` | The router timed out | Check the router is reachable and not overloaded |
| `rejected the credentials` | The token expired and the password was refused | Reauthenticate, or update the password in **Reconfigure** |
| `could not <action>: <router error>` | The router returned an error | The router refused the operation; check the router's own UI and logs |
| `failed to <action>: <error>` | Unexpected error | Check **Settings → System → Logs** for the traceback |

## TLS certificate errors

Routers ship with self-signed certificates. If **Verify SSL Certificate** is enabled and the certificate is self-signed, every request fails.

Turn **Verify SSL Certificate** off in the integration options, and reload. The integration also raises a repair issue under **Settings → System → Repairs** while verification is enabled, explaining this. See [SSL Verification](./ssl-verification.md).

## Polling feels slow

The integration polls rather than subscribing to events, and the interval is not configurable per entry. Options:

- Enable **Faster updates (parallel fetching)** to shorten each refresh. Test whether your router handles the concurrency.
- Disable entities you do not use, which reduces the work per poll.
- For a specific value that needs to be fresher, call `glinet_router.refresh_clients` or `glinet_router.scan_wifi` from an automation instead of lowering the global interval.

## Device trackers flap between home and away

Clients briefly drop off the router's client list when they sleep, which looks like a departure. Raise **Away Delay** in the options. The default is 180 seconds; a larger value suppresses the flicker at the cost of slower departure detection.

## Collecting information for an issue

When opening an issue, include:

1. Router model and firmware version (**System → Overview**).
2. Home Assistant version and the integration version.
3. A diagnostics download from the integration entry.
4. The relevant log lines around the problem, with `logger: custom_components.glinet_router` set to `debug` in `configuration.yaml` if the default logs are not enough.
