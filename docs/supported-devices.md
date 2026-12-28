# Supported Devices

The integration works with GL.iNet routers that expose the local JSON-RPC API at `/rpc`. That covers firmware 3.216 and newer, including the 4.x line-up, but not every model and firmware combination has been tested.

## Tested

These models have been used during development and are known to work:

| Model | Line | Notes |
| --- | --- | --- |
| GL-MT3000 (Beryl AX) | Travel | Full support, including cellular when a modem is attached |
| GL-AXT1800 (Slate AX) | Travel | Full support |
| GL-MT2500 (Brume 2) | Home | No WiFi interfaces |
| GL-AX1800 (Flint) | Home | Full support |
| GL-MT6000 (Flint 2) | Home | Full support |
| GL-SFT1200 (Opal) | Travel | Reduced feature set, see below |

## Expected to work

Any GL.iNet router on firmware 3.216 or newer, or on the 4.x line, should work. The integration probes for each feature group during setup and registers only what the router reports. Commonly reported working models include:

- GL-MT1300 (Beryl), GL-MT300N-V2 (Mango), GL-MV1000 (Brume)
- GL-AR750 / AR750S (Slate), GL-AR300M (Shadow)
- GL-X750 (Spitz), GL-X300B (Collie), GL-XE300 (Puli)
- GL-A1300 (Slate Plus), GL-B1300 (Convexa-B)

## Capability matrix

Not every model supports every feature. The integration detects what is available and skips the rest without breaking setup.

| Capability | Requirement |
| --- | --- |
| Core telemetry (load, memory, uptime, WAN) | All models |
| WiFi interface controls | Models with WiFi radios |
| CPU temperature | Models with a temperature sensor |
| Fan control | Models with a fan (e.g. Flint, Beryl AX) |
| Cellular / modem entities | Models with a modem or USB modem attached, or 4G/5G models |
| SMS | Cellular models with SMS support in firmware |
| Repeater and site survey | Models with a repeater radio |
| MCU battery and OLED | GL-XE300 (Puli) and similar MCU-equipped models |
| AdGuard Home | Models with AdGuard Home installed |
| WireGuard / OpenVPN client and server | Models whose firmware exposes the VPN endpoints |
| Tailscale / ZeroTier | Models with those packages installed |
| Firewall, DMZ, port forwards | Firmware that exposes the firewall API |
| KMWAN / MWAN3 multi-WAN | Models with multi-WAN support |
| Parental and access control | Firmware that exposes the black/white list API |

## Not supported

- **Firmware without the `/rpc` endpoint.** Very old firmware, and firmware that only exposes a CGI API, is not supported. Setup reports `cannot_connect`.
- **Cloud-only features.** Anything reachable only through GoodCloud or the GL.iNet mobile app is out of scope.
- **Non-GL.iNet routers.** Despite sharing OpenWrt as a base, other vendors' routers do not expose this API.
- **Stock OpenWrt on GL.iNet hardware.** Flashing plain OpenWrt removes the GL.iNet JSON-RPC API, so the integration stops working.

## Reporting a new model

If your router works but is not listed, open an issue with:

1. The model name and firmware version (from the router's **System → Overview** page).
2. Which feature groups you enabled.
3. Any entities or services that are missing compared with the capability matrix above.

Attach a diagnostics download from the integration entry. It is sanitized automatically: passwords, tokens, MAC addresses, and phone numbers are masked before the file is written.
