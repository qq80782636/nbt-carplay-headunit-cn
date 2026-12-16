# BMW NBT Wired CarPlay — Enhanced Edition

[![中文](https://img.shields.io/badge/%F0%9F%87%A8%F0%9F%87%B3%20%E4%B8%AD%E6%96%87%E7%89%88-%E7%82%B9%E8%BF%99%E9%87%8C-red?style=for-the-badge)](README_CN.md) [![English](https://img.shields.io/badge/EN-English-blue?style=for-the-badge)](README.md)

> **Full Chinese localization · reverse-camera crash fix · custom key mapping** — a deeply customized CarPlay / Android Auto package for the original BMW **NBT head unit** (F-series iDrive, 2013–2016, QNX 6.5 x86).
> Based on [valinet/nbt-android-auto](https://github.com/valinet/nbt-android-auto) and [JayJay3071/nbt-android-auto](https://github.com/JayJay3071/nbt-android-auto), daily-driven and car-verified item by item on a 2017 BMW 5-series (F18).

**Not for** NBT Evo, CIC, or newer iDrive systems.

## v2026.12.16 highlights (based on valinet 12.14.48)

- **CarPlay waiting page at boot**: cold boot lands on the CarPlay entry page with or without a phone - no manual navigation
- **Cold-boot black screen / no auto-show fix**: the early focus grab dropped by iDrive is re-armed instead of lost
- **iDrive knob tilt controls CarPlay**: push the knob up/down/left/right as directional keys (full ±127 travel, car-verified)
- **Disconnect means disconnect**: unplugging no longer jumps to the music collection - returns to the CarPlay waiting page
- **BMW icon exits to the iDrive main menu**: fixed landing page instead of a random one
- **500 mA charging option**: for cars that drop the connection seconds after connecting - tick it in Advanced and reboot
- **Fully Chinese UI**: advanced settings, connection progress and audio-source picker all localized
- **Harman Kardon F3 8-channel**: entries in both Multimedia and ConnectedDrive; F6 hi-fi stereo as fallback for no-audio cars
- **MODE switches audio source only**: the screen stays in CarPlay
- **Steering-wheel roller control**: track switch / play-pause / double-click toggles Now Playing & Navigation / long press takes over the CarPlay menu
- **Console MENU long-press 5s reboots the head unit**: one-key rescue for disconnects and freezes
- Companion project: wireless CarPlay bridge, open source, auto-reconnect when you get in the car

## What is enhanced over upstream

### Chinese localization (key for mainland users)
- **Cluster navigation in Chinese**: road names on the instrument cluster no longer show as question marks or garbled text — the cluster expects **UTF-16BE**, not UTF-8, and this project fixes exactly that
- **Chinese HMI menus**: the plugin menu interface is fully translated
- **Chinese volume popup**: "Entertainment/Telephone" labels on the volume bar display in Chinese

### Key customization (car-verified)
| Key | Action | Function |
|---|---|---|
| Steering-wheel roller | Scroll up/down | Track switch |
| Steering-wheel roller | Single click | Play / pause |
| Steering-wheel roller | Double click | Toggle "Now Playing" and "Navigation" |
| Steering-wheel roller | Long press | Enter CarPlay home and take over the menu: scroll to navigate, click to confirm, auto-releases after 3s idle |
| Steering-wheel voice | Short press | Siri directly (stock voice suppressed) |
| Steering-wheel phone | Short press | CarPlay phone UI (contacts / recents) |
| Console MENU | Long press 5s | Reboot the head unit (rescues disconnects/freezes) |
| Console MODE | Short press | Switches audio source only — screen stays in CarPlay |
| Console knob | Tilt up/down/left/right | CarPlay menu directional control |


### Stability fixes (each one earned on a real car)
- **Reverse-camera crash eliminated**: upstream protection only covered the first second of reverse; on longer reverses the restored video output crashes the window server. Now protected for the entire reverse + 3 s after exit + whenever PDC is active (verified with 20+ consecutive reverses)
- **Startup audio crackle fix**: merges valinet's 12.08 audio architecture + decoder thread priority boost + 300 ms buffering
- **Volume jump fix**: filters the abrupt volume commands the iPhone sends when switching audio streams
- **MEDIA resume without pause**: entering "Now Playing" no longer pauses the playing track first
- **Multi-detent roller decoding**: fast roller turns report multiple detents at once (0x81/0x7d etc.) which upstream discarded as "dead roller" — now handled step by step

## Install

### Prerequisites
1. **Head unit SSH unlocked** — root password `ts&SK412` (generic NBT). If you have flashed JayJay/valinet before, you are already unlocked
2. ENET cable direct to laptop; head unit at `169.254.199.99`
3. (Mostly unneeded) if the CarPlay menu entry doesn't appear after install, enable `A4A_REMOTE_APPS`/`REMOTE_HMI`/`CONNECTED_DRIVE` on HU_NBT with AiCoder or BimmerCode — see the full tutorial appendix

**Full tutorial (zero to CarPlay): see [完整教程.md](完整教程.md)** — root unlock, coding, install, verification end to end. No command line? Use [AI安装提示词.md](AI安装提示词.md) and let AI do the work.

### Steps
1. Download `NBT-CarPlay-CN-Installer-2026.12.16.exe` from Releases (Windows GUI, double-click; Mac/Linux use the Python version in the zip)
2. Run the installer, enter root password `ts&SK412`, fully automatic
3. The installer restarts the HMI automatically. **NEVER run `/sbin/shutdown` on the head unit** — it bricks the unit until you disconnect the battery!

### Wired or wireless?
This project gives you **wired CarPlay** (iPhone on a cable). For **wireless CarPlay** (automatic connection when you get in), pair it with the wireless bridge board — open source image at the sister project: [nbt-carplay-wireless-bridge](https://github.com/qq80782636/nbt-carplay-wireless-bridge)

## Disclaimer
- Flash at your own risk. Tested on two cars only (F18 verified, developer's F30/F07)
- Not affiliated with BMW Group or BlackBerry in any way

## Credits
- **Valentin Radu (valinet)** — virtually all core work of the original project
- **JayJay3071** — integration and installer
