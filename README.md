# BMW NBT Wireless CarPlay / Android Auto — CN Enhanced Edition

[![中文文档](https://img.shields.io/badge/%E4%B8%AD%E6%96%87%E6%96%87%E6%A1%A3-README__CN-red?style=for-the-badge)](README_CN.md)

> **Wireless CarPlay on the original BMW NBT with a ~$3 USB Wi-Fi stick** — a deeply customized, car-verified Chinese-localized package for the BMW NBT head unit (F-series iDrive 4, 2013–2016, QNX 6.5).
> Based on [valinet/nbt-aacp](https://github.com/valinet/nbt-aacp) `test/next` (2026-12-21, build 126), verified item by item on a 2017 BMW 5-series (F18).

**Not for** NBT Evo, CIC, or newer iDrive systems.

## W4c (2026-12-22) highlights

- **Fast wireless connect**: 1 s first Bluetooth scan round, 3 s rescan interval without sleep; phone-seen fallback 15 s → 8 s; start command re-sent after 6 s instead of 10
- **Any-order bring-up**: Bluetooth and Wi-Fi can come up in any order, the link still establishes
- **Chinese progress page on every connection action** (first connect, reconnect, cable or wireless); disconnect drops back to the iDrive screen in about a second
- **Fully Chinese UI**: settings menus, connection steps, volume popup, about page; cluster navigation road names in proper Chinese (UTF-16BE fix)
- **Steering-wheel roller shortcuts**: track switch / play-pause / double-click toggles Now Playing + navigation / long press takes over the CarPlay menu
- **Console MENU long-press 5 s reboots the head unit**
- Recents and favourites survive momentary wireless dips
- All upstream build-126 fixes: reverse-camera crash batch, audio burst-loss fixes, wireless Android Auto over car Bluetooth RFCOMM, lwip no longer writes core dumps to flash

## USB Wi-Fi stick support (the ~$3 wireless path)

The head unit itself hosts the 5 GHz `BMW_CarPlay` hotspot (802.11ac, channel 36) on a small USB stick — no CarPlay box needed:

| Stick | VID:PID | Chipset | Notes |
|---|---|---|---|
| **Realtek Wi-Fi + BT composite (recommended)** | `0bda:0823` | RTL8821AU | One stick carries both the Wi-Fi hotspot and the phone's Bluetooth link. Requires the installer's one-click **io-usb patch** (the stock USB driver rejects its zero-bandwidth endpoints) |
| TP-Link Archer T2U Nano | `2357:011e` | RTL8821AU | Wi-Fi only |
| TP-Link Archer T3U Nano | `2357:012e` | RTL8812BU | Wi-Fi only |
| TP-Link Archer T3U | `2357:012d` | RTL8812BU | Wi-Fi only |
| Mercusys MA30N AC1300 Nano | `2c4e:010a` | RTL8812BU | Wi-Fi only |

The chip and the USB VID:PID must both match — same-model sticks are sold with different chipsets. Connection priority: cable > wireless bridge board > USB Wi-Fi stick > onboard Wi-Fi (off by default).

## Install

Windows 7–11 installer (Chinese UI), ENET cable to the car, guided step by step. Composite-stick users click the io-usb patch button once after flashing and reboot. Full uninstaller included.

## Credits and license

Upstream author [valinet](https://github.com/valinet/nbt-aacp) and community contributors. License: **PolyForm Noncommercial 1.0.0 + GPL-3.0** — noncommercial use only, see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md). Chinese integration: 布拉格 (Douyin kk80782636).
