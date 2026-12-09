# 宝马 NBT 主机 CarPlay 中文增强版

> 适用于宝马原厂 **NBT 主机**（F系 iDrive，2013–2016，QNX 6.5 x86）的 CarPlay / Android Auto 增强包。
> 基于 [valinet/nbt-android-auto](https://github.com/valinet/nbt-android-auto) 与 [JayJay3071/nbt-android-auto](https://github.com/JayJay3071/nbt-android-auto) 深度定制，在一台 2017 款宝马 5 系（F18）上日常实车使用、逐项验证。

**不适用** NBT Evo、CIC 或更新款的 iDrive。

## 相比原版增强了什么

### 中文本地化（大陆用户重点）
- **液晶仪表导航中文路名**：原车仪表显示 CarPlay 导航时，路名不再是问号或乱码——仪表的中文编码不是 UTF-8 而是 **UTF-16BE**，本项目已修正
- **NBT 菜单汉化**：插件菜单界面中文化
- **音量弹窗中文**：音量条上的"娱乐/电话"等标签中文显示

### 按键定制（实车验证）
| 按键 | 短按 | 长按（约1秒） |
|---|---|---|
| 中控 MEDIA | CarPlay"播放中"界面，音乐自动续播 | CarPlay 主屏（小组件） |
| 中控 TEL | CarPlay 最近通话 | CarPlay 主屏 |
| 方向盘电话键 | CarPlay 最近通话 | CarPlay 主屏 |
| 方向盘语音键 | 直接唤醒 Siri（原车语音已压制） | — |
| 方向盘滚轮 | 切歌 / 电话界面内滚动列表 | 按压 = 播放/暂停 |

- 全部按键带 2 秒防连击，快速连按不会跳出 CarPlay
- 电话界面内滚轮自动切换为"菜单滚动"模式，离开后自动恢复切歌

### 稳定性修复（都是实车踩出来的坑）
- **倒车花屏/重启根除**：原版保护只覆盖倒挡第 1 秒，倒车时间一长画面恢复输出就会撞崩窗口服务器。已改为倒挡全程 + 退出后 3 秒 + PDC 开启期间全程保护（实车连续倒车 20+ 次验证）
- **音乐启动爆音/撕裂声修复**：合并 valinet 12.08 新音频架构 + 解码线程提权 + 300ms 缓冲
- **切 App 音量忽大忽小修复**：过滤 iPhone 切换音频流时下发的音量突变指令
- **MEDIA 键续播不暂停**：进"播放中"界面不再把正在放的歌暂停一遍
- **滚轮多格识别**：快速拧滚轮时车机一次上报多个刻度（0x81/0x7d 等），原版直接丢弃导致"滚轮失灵"，已修正为逐格处理

## 安装

### 前置条件
1. 车机已解锁 SSH（root 密码自行查阅 supramkv 论坛帖）
2. BimmerCode 给 HU_NBT 开通三项编码：`A4A_REMOTE_APPS`、`REMOTE_HMI`、`CONNECTED_DRIVE`
3. ENET 线直连笔记本，车机地址 `169.254.199.99`

### 步骤
1. **先按上游教程安装 [JayJay3071/nbt-android-auto](https://github.com/JayJay3071/nbt-android-auto) 原版**（用他的安装器）
2. 下载本项目 Release 里的 `nbt-cn-enhanced.zip`，解压出三个文件：`nbt_carplay`、`nbt_decoder`、`nbt_knob`
3. 用 SSH 覆盖到车机 `/var/opt/hmi/data/rw/NbtAndroidAutoRT/` 目录（先备份原文件！）
4. 用诊断复位重启车机——**绝对不要在车机上运行 `/sbin/shutdown`**，会导致主机锁死只能断电瓶！

```
# 覆盖示例（Linux/Mac；Windows 用 plink）
scp nbt_carplay nbt_decoder nbt_knob root@169.254.199.99:/var/opt/hmi/data/rw/NbtAndroidAutoRT/
```

### 无线 CarPlay
配合无线桥接板可实现无线 CarPlay，开源镜像见姊妹项目：[nbt-carplay-wireless-bridge](https://github.com/qq80782636/nbt-carplay-wireless-bridge)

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
