# BMW NBT Wired CarPlay — Enhanced Edition

[![中文](https://img.shields.io/badge/%F0%9F%87%A8%F0%9F%87%B3%20%E4%B8%AD%E6%96%87%E7%89%88-%E7%82%B9%E8%BF%99%E9%87%8C-red?style=for-the-badge)](README_CN.md) [![English](https://img.shields.io/badge/EN-English-blue?style=for-the-badge)](README.md)

> **Full Chinese localization · reverse-camera crash fix · custom key mapping** — a deeply customized CarPlay / Android Auto package for the original BMW **NBT head unit** (F-series iDrive, 2013–2016, QNX 6.5 x86).
> Based on [valinet/nbt-android-auto](https://github.com/valinet/nbt-android-auto) and [JayJay3071/nbt-android-auto](https://github.com/JayJay3071/nbt-android-auto), daily-driven and car-verified item by item on a 2017 BMW 5-series (F18).

**Not for** NBT Evo, CIC, or newer iDrive systems.

## What is enhanced over upstream

### Chinese localization (key for mainland users)
- **Cluster navigation in Chinese**: road names on the instrument cluster no longer show as question marks or garbled text — the cluster expects **UTF-16BE**, not UTF-8, and this project fixes exactly that
- **Chinese HMI menus**: the plugin menu interface is fully translated
- **Chinese volume popup**: "Entertainment/Telephone" labels on the volume bar display in Chinese

### Key customization (car-verified)
| Key | Short press | Long press (~1s) |
|---|---|---|
| Console MEDIA | CarPlay "Now Playing", music auto-resumes | CarPlay home screen (widgets) |
| Console TEL | CarPlay recent calls | CarPlay home screen |
| Steering-wheel phone | CarPlay recent calls | CarPlay home screen |
| Steering-wheel voice | Siri directly (stock voice suppressed) | — |
| Steering-wheel roller | Track switch / scrolls lists inside phone UI | Press = play/pause |

- All keys carry 2-second debounce — rapid presses won't bounce you out of CarPlay
- Inside the phone UI the roller automatically switches to menu-scroll mode, and restores track-switching when you leave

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
1. Download `NBT-CarPlay-CN-Installer-2026.12.09.exe` from Releases (Windows GUI, double-click; Mac/Linux use the Python version in the zip)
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
