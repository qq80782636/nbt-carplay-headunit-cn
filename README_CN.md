# 宝马 NBT 主机有线 CarPlay 中文增强版——全汉化 · 倒车花屏修复 · 快捷键定制
[![中文](https://img.shields.io/badge/%F0%9F%87%A8%F0%9F%87%B3%20%E4%B8%AD%E6%96%87%E7%89%88-%E7%82%B9%E8%BF%99%E9%87%8C-red?style=for-the-badge)](README_CN.md) [![English](https://img.shields.io/badge/EN-English-blue?style=for-the-badge)](README.md)

> 适用于宝马原厂 **NBT 主机**（F系 iDrive，2013–2016，QNX 6.5 x86）的 CarPlay / Android Auto 增强包。
> 基于 [valinet/nbt-android-auto](https://github.com/valinet/nbt-android-auto) 与 [JayJay3071/nbt-android-auto](https://github.com/JayJay3071/nbt-android-auto) 深度定制，在一台 2017 款宝马 5 系（F18）上日常实车使用、逐项验证。

**不适用** NBT Evo、CIC 或更新款的 iDrive。

## v2026.12.16（基于 valinet 12.14.48）亮点

- **开机自动亮 CarPlay 等待页**：冷启动不用手点，插不插手机都直接进 CarPlay 页面等着
- **冷启动黑屏久/不自动进 CarPlay 修复**：开机早期抢占焦点被 iDrive 丢弃后不再石沉大海
- **大旋钮四向掰动控制 CarPlay**：上下左右掰动 = CarPlay 菜单方向键（满幅±127，实车验证）
- **断开就是断开**：拔线/断连不再跳"音乐收藏"，自动回到 CarPlay 等待页
- **BMW 图标固定回 iDrive 主菜单**：不再每次落到不同页面
- **500mA 充电选项**：连上秒断/反复断联的车，高级设置里勾上重启试试
- **全中文界面**：高级设置、连接步数、音源选择全部汉化
- **哈曼卡顿 F3 八声道**：多媒体 + 互联驾驶双入口；F6 高保真双声道兜底，重启生效
- **MODE 只切音源**：画面常驻 CarPlay
- **方向盘滚轮全操控**：切歌 / 播放暂停 / 双击切换播放中与导航 / 长按接管 CarPlay 菜单
- **中控 MENU 长按5秒重启车机**：断开、卡顿一键自救
- **无线 CarPlay 桥接方案**姊妹项目同步开源，上车自动回连

## 相比原版增强了什么

### 中文本地化（大陆用户重点）
- **液晶仪表导航中文路名**：原车仪表显示 CarPlay 导航时，路名不再是问号或乱码——仪表的中文编码不是 UTF-8 而是 **UTF-16BE**，本项目已修正
- **NBT 菜单汉化**：插件菜单界面中文化
- **音量弹窗中文**：音量条上的"娱乐/电话"等标签中文显示

### 按键定制（实车验证）
| 按键 | 操作 | 功能 |
|---|---|---|
| 方向盘滚轮 | 上下滚动 | 切歌 |
| 方向盘滚轮 | 单击 | 播放 / 暂停 |
| 方向盘滚轮 | 双击 | 「播放中」与「导航」界面交替切换 |
| 方向盘滚轮 | 长按 | 进入 CarPlay 主屏并接管菜单：滚动翻页、轻按确认，3秒无操作自动释放回归切歌 |
| 方向盘语音键 | 短按 | 直接唤醒 Siri（原车语音已压制） |
| 方向盘电话键 | 短按 | CarPlay 电话界面（通讯录/通话记录） |
| 中控 MENU | 长按5秒 | 重启车机（救断开/卡顿） |
| 中控 MODE | 短按 | 只切音源，画面常驻 CarPlay |
| 中控大旋钮 | 上下左右掰动 | CarPlay 菜单方向控制（在 CarPlay 界面内） |


### 稳定性修复（都是实车踩出来的坑）
- **倒车花屏/重启根除**：原版保护只覆盖倒挡第 1 秒，倒车时间一长画面恢复输出就会撞崩窗口服务器。已改为倒挡全程 + 退出后 3 秒 + PDC 开启期间全程保护（实车连续倒车 20+ 次验证）
- **音乐启动爆音/撕裂声修复**：合并 valinet 12.08 新音频架构 + 解码线程提权 + 300ms 缓冲
- **切 App 音量忽大忽小修复**：过滤 iPhone 切换音频流时下发的音量突变指令
- **MEDIA 键续播不暂停**：进"播放中"界面不再把正在放的歌暂停一遍
- **滚轮多格识别**：快速拧滚轮时车机一次上报多个刻度（0x81/0x7d 等），原版直接丢弃导致"滚轮失灵"，已修正为逐格处理

## 安装

### 前置条件
1. **车机已解锁 SSH**——root 密码 `ts&SK412`（NBT 通用）。没解锁的自行解决（U盘免费解锁，教程里给了论坛原帖链接）；装过 JayJay/valinet 原版的 = 已解锁
2. ENET 线直连笔记本，车机地址 `169.254.199.99`
3. （多数车不需要）如装完菜单不显示 CarPlay 入口，再用 AiCoder或BimmerCode 给 HU_NBT 开通 `A4A_REMOTE_APPS`/`REMOTE_HMI`/`CONNECTED_DRIVE`——详见完整教程附录

**完整教程（从零到CarPlay）见 [完整教程.md](完整教程.md)**——root解锁、编码、安装、验证一条线。不会命令行可用 [AI安装提示词.md](AI安装提示词.md) 让AI代劳。

### 步骤
2. 下载 Release 里的 `NBT-CarPlay-CN-Installer-2026.12.16.exe`（Windows图形界面，双击即用；Mac/Linux用zip里的Python版）
3. 运行安装器，输入 root 密码 `ts&SK412`，全自动安装
4. 安装器会自动重启 HMI。**绝对不要在车机上运行 `/sbin/shutdown`**，会导致主机锁死只能断电瓶！


### 有线还是无线？
本项目装完是**有线 CarPlay**（iPhone插数据线）。想要**无线 CarPlay**（上车自动连）需配合无线桥接板，开源镜像见姊妹项目：[nbt-carplay-wireless-bridge](https://github.com/qq80782636/nbt-carplay-wireless-bridge)

## 免责声明
- 刷机有风险，操作需自担。仅在两台车上测试过（F18 实测，开发者 F30/F07）
- 本项目与宝马集团、黑莓公司无任何关联

## 致谢
- **Valentin Radu (valinet)** — 原版项目的几乎所有核心工作
- **JayJay3071** — 整合与安装器

---

# BMW NBT CarPlay — Chinese Enhanced Edition

A deeply customized build of [valinet/nbt-android-auto](https://github.com/valinet/nbt-android-auto) for the original BMW NBT head unit (F-series iDrive, QNX 6.5 x86), daily-driven and car-verified on a 2017 BMW 5-series (F18).

**Enhancements over upstream:** UTF-16BE cluster navigation text (fixes garbled Chinese road names), Chinese HMI menus, remappable console/steering-wheel keys (short/long press), reverse-camera crash fix, audio crackle fix, volume-jump filter, multi-detent roller decoding, and 2-second key debounce. See the Chinese section above for the full feature table.

**Install:** flash upstream JayJay3071 first, then overwrite the three binaries in `/var/opt/hmi/data/rw/NbtAndroidAutoRT/`, reset via diagnostics — **never `/sbin/shutdown`**.
