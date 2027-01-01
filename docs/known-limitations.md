# Known Limitations

This integration talks to the router's local JSON-RPC API at `/rpc`. Several limitations follow from that, and from how GL.iNet firmware differs between models and versions.

## Firmware

- **Firmware 3.216+ or 4.x only.** Firmware that does not expose the local JSON-RPC API at `/rpc` cannot be used. The integration detects the API during setup and reports `cannot_connect` when it is missing.
- **Some features disappear between firmware versions.** GL.iNet has removed and re-added endpoints across releases. When an endpoint is missing, the integration disables the related entities instead of failing setup, so the rest of the router keeps working.
- **Legacy cellular sensors are firmware dependent.** `Cellular RSSI` and `Cellular network` are only registered on firmware 4.8 and older, because 4.9 stopped reporting the values they read.
- **The router must allow local admin access.** If the router's web UI is restricted to certain networks, Home Assistant must be on an allowed network.

## Authentication

- **Admin password only.** The integration authenticates as `root` with the router's admin password. There is no read-only or API-specific credential, so the integration has the same access as the web UI.
- **Changing the password requires reauthentication.** Home Assistant prompts for the new password. You do not need to remove and re-add the integration.
- **Session tokens expire.** The integration renews them automatically and falls back to a full login. A router that has been offline for a long time may need one refresh cycle before entities update.

## Polling and performance

- **Data is polled, not pushed.** The router has no event stream, so the integration reads every value on each refresh. Entity state can be up to one polling interval stale.
- **Polling interval is not user configurable.** A single interval is chosen to suit most routers. If you need a different cadence, set a custom polling interval for the integration in Home Assistant, or disable entities you do not need.
- **Small routers are slower.** The `Faster updates (parallel fetching)` option shortens each refresh but puts more concurrent load on the router. It is off by default because travel routers handle sequential requests better.
- **Large client lists cost more.** Discovering all devices (`Discover unknown devices`) creates a device tracker and several sensors per client. On a busy network this is a lot of entities; see [Unknown Device Management](./unknown-devices.md). If you do not need client monitoring at all, turn off **Track devices** to skip the client polling entirely.

## Entities and devices

- **Disabled features create no entities.** If a feature group is not in **Enabled features**, its entities are not registered and its services are not available.
- **Count sensors have no unit.** Home Assistant has no unit for a count, so `Connected clients`, `Unread messages`, `Firewall rules`, `Port forwards` and the server user counts report bare numbers. Do not add a unit to them: statistics are keyed on the unit, so introducing one where there was none suppresses the existing history.
- **Some entities are disabled by default.** High-frequency diagnostics are off by default to keep history small: the three load-average sensors, and the per-client **Download rate** and **Upload rate** sensors. The per-client totals stay enabled, because those are the values worth keeping. Enable a disabled entity in its entity settings if you want it.
- **Turning off device tracking removes the client entities.** The client list is not polled while **Track devices** is off, so the per-client entities and the five client-derived sensors disappear. Client devices other integrations also provide are kept in the registry; only this integration's entities are removed. Re-enabling tracking recreates them.
- **Entity IDs changed in v1.7.0.** Unique IDs moved to a `uid/<mac>/...` format. Existing entities keep working, but customizing them requires the unique ID, and re-adding the router creates new entities.
- **Cellular entities depend on what the modem reports.** If the modem reports only an LTE serving cell, only the 4G sensors appear. If it reports only an NR cell, only the 5G sensors appear. While the cell state is unknown, every sensor stays registered.

## Network

- **Router renumbering requires rediscovery or reconfiguration.** DHCP discovery updates the stored address automatically when the router appears with a new IP. If discovery is unavailable, use **Reconfigure** on the integration entry.
- **TLS verification is off by default.** Routers ship with self-signed certificates, which cannot be validated. Enable **Verify SSL Certificate** only if the router uses a certificate your Home Assistant host already trusts.
- **One integration instance per router.** The same router cannot be added twice; the second attempt aborts with "already configured".

## What this integration does not do

- It does not modify anything on the router unless you trigger an action, toggle a switch, or change an option. Removing the integration leaves the router's own configuration untouched.
- It does not support cloud features that are only reachable through the GL.iNet app or GoodCloud.
- It does not expose the router's own firmware flashing beyond the update entity, which triggers the router's built-in online upgrade.
