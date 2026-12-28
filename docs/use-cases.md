# Use Cases

What people actually do with this integration, and how. Each section names the entities and actions involved so you can adapt it.

## Watch internet health and react to outages

The integration creates a WAN status sensor per interface and IP version, plus uptime and load sensors. That is enough to detect and notify on outages.

- Trigger on `sensor.<router>_wan_status` changing to `Down` (the WAN status entity is a sensor reporting `Up`, `Down`, or `Unknown`). GL.iNet reports `0` as up and `1` as down, which the sensor maps to a readable state.
- Add a delay before notifying so a brief reconnect does not page you.
- Pair with `sensor.<router>_uptime` to distinguish "the WAN dropped" from "the router rebooted".

See [System Sensors](./system-sensors.md) and [Automation Templates](./automations.md).

## Automate cellular data limits

On a metered connection, the traffic sensors track usage and reset dates per SIM slot, and the integration can warn before you run out.

- `sensor.<router>_<sim>_total_traffic` reports bytes used, with `TOTAL_INCREASING` state class, so it works with the utility meter helper.
- `sensor.<router>_<sim>_days_until_reset` and `_data_limit` give the remaining window and the configured cap.
- Automate a notification at 80% of the limit, and a second one on the reset day.

Only the SIM slots the router reports get sensors, so a single-SIM modem produces one set.

## Control WiFi radios and guest networks

Each WiFi interface becomes a switch, with the SSID, encryption, and guest flag as attributes.

- Turn guest WiFi off on a schedule, or when nobody is home.
- Include the guest WiFi in a "leaving the house" scene that disables it after a delay.
- Use `select.<router>_wifi_network` to switch which network the repeater uplinks to.

See [Core Switches](./core-switches.md).

## Manage devices and screen time

The device tracker and parental control entities cover two different jobs.

- **Presence:** every connected client becomes a device tracker once discovery is enabled. Use these for room-level presence, or to confirm a device is home.
- **Access control:** the parental control switches and selects assign a client to a group, schedule that group, and toggle internet access per client.

A common pattern is a script that grants an extra 30 minutes: call `glinet_router.parental_control_set_temporary_override`, then let the schedule take over again.

See [Parental Control](./parental-control-feature.md), [Access Control](./access-control.md), and [Device Trackers](./device-trackers.md).

## Route traffic through VPNs on demand

WireGuard, OpenVPN, Tailscale, and ZeroTier are exposed as switches, with one switch per tunnel where the firmware reports tunnels.

- Turn a WireGuard client tunnel on when a streaming service is needed, and off afterwards.
- Keep a kill switch: an automation that stops all VPN clients if the tunnel you rely on drops.
- The firmware allows one firmware action at a time on some models, so avoid firing several VPN switches in the same second.

See [WireGuard Client](./wireguard-client.md), [OpenVPN Client](./openvpn-client.md), and [Tailscale](./tailscale.md).

## Use the router as a network sensor for automations

Beyond entities, the router reports things Home Assistant otherwise cannot see.

- **Repeater site survey:** `glinet_router.scan_wifi` returns nearby networks with signal strength, useful for choosing a channel or an uplink.
- **Firewall and port forwards:** create rules from an automation instead of the router UI, so the change is tracked.
- **SMS:** send and receive messages through `glinet_router.send_sms`, which is handy as an out-of-band notification path when the internet is down.
- **Raw API access:** `glinet_router.playground` calls any JSON-RPC method, so you can use a router feature the integration does not model yet.

See [Services & Actions](./services.md), [SMS](./sms.md), and [API Playground](./playground.md).

## Monitor router health over time

Long-term statistics work on the numeric sensors because they carry `state_class`.

- Graph `CPU temperature`, `Memory usage`, and `Load avg` to spot a router that is struggling before it drops connections.
- Track `Flash usage` to catch log growth.
- Load averages are disabled by default because they change constantly; enable them only if you are actively investigating.

See [MCU Battery](./mcu-battery.md) and [Smart Fan](./smart-fan.md) for the hardware-specific sensors.
