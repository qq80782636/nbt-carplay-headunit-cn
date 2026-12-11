# AI 诊断提示词：NBT CarPlay B槽按 MEDIA 键暂停不续播问题

> 使用方法：把本文件**全部内容**复制粘贴给豆包 / DeepSeek / ChatGPT 等 AI，然后按 AI 的引导一步步操作即可。你不需要懂技术，AI 会告诉你每一步做什么。

---

## 一、我的情况（说给 AI 听的背景）

我有一辆宝马（原厂 NBT 主机，F 系 iDrive），刷了开源 CarPlay 系统的「中文增强版 v2026.12.12 无声修复版」。

**我遇到的问题**：因为 A 槽没声音，我按说明在车机 CarPlay「设置 → 关于」里把槽位切到了 **B 槽**。切 B 槽后声音有了，但是有一个新问题：

> **当我不在 CarPlay 界面时（比如在车机主菜单或其他页面），按中控台上的 MEDIA 键，会跳到 CarPlay 的"正在播放"界面，但是音乐会暂停住，不会自动继续播放。**

请你（AI）帮我远程诊断这个问题。我没用过这套系统，完全是新手，请你把每一步操作都讲得**非常具体**（点哪里、输什么、看到什么算成功）。

## 二、这套系统是什么（技术背景知识，供你理解）

这是把 CarPlay 刷进宝马原厂 NBT 车机的开源项目，相关开源地址：

- **中文增强版（我刷的）**：https://github.com/qq80782636/nbt-carplay-headunit-cn
- **上游原版（valinet）**：https://github.com/valinet/nbt-android-auto
- **无线桥接方案**：https://github.com/qq80782636/nbt-carplay-wireless-bridge

系统结构简述：

1. 车机里有 **A/B 两个槽位**（slot-a / slot-b），各存一套完整系统，互备防砖。文件都在 `/var/opt/hmi/data/rw/NbtAndroidAutoRT/slot-a/` 和 `slot-b/` 下，当前用哪个槽由 `/var/opt/hmi/data/rw/NbtAndroidAutoRT/slot` 文件内容（一个字母 a 或 b）决定。
2. **我现在用的是 B 槽**。B 槽和 A 槽的唯一区别是 `boot.sh` 启动脚本里多了两行环境变量，把音频路线从 valinet 12.9 默认的 **f3 路线**（input_multich_0，八声道 44.1kHz）切回了**第一版的 f6 经典路线**（input_stereo_1）：
   ```
   export NBT_AA_MEDIA_OUT=input_stereo_1
   export NBT_AUX_SOURCE=f6
   ```
   因为很多车型的 f3 通道不出声，f6 通用。我的车就是 f3 无声、f6 有声。
3. 关键程序：
   - `nbt_knob`：iDrive 旋钮/按键处理程序。负责 MODE 键音源切换的暂停/续播、MEDIA/TEL/NAV 快捷键重定向到 CarPlay、音源表监听等。**本次问题最可疑的就是它。**
   - `nbt_carplay`：CarPlay 协议程序，音频 PCM 输出、按键转发接收。
   - `native_service`：总服务，拉起所有程序。
   - `libNbtAndroidAutoMain.so`：HMI 插件，负责界面注册和屏幕显示。

## 三、问题的技术机理（目前的最强假设）

MEDIA 键的行为设计是：按下后同时有两个接收者——

1. 按键被重定向转发给手机（CarPlay 打开"正在播放"界面，即 nowplaying: UI 请求）；
2. **iDrive 自己也会收到一份 MEDIA 键**，它会跳转到它自己的媒体页面。系统本来有"撤销"机制：检测到 iDrive 跳屏后自动发 BACK 键撤销，然后把 CarPlay 拉回前台。

**问题在于**：在 f6 音源路线下，iDrive 对 f6 这种"没有播放器页"的音源，跳媒体页时可能**连带把音频主音源切走**（切到收音机/音乐收藏等）。音源离开 f6 时，`nbt_knob` 的暂停机制检测到后给手机发了暂停键（这是设计如此的正常功能）；但之后**没有任何机制把音源切回 f6**，于是手机就一直保持暂停，音乐无声——表现就是"按 MEDIA 进正在播放，但暂停了不续播"。

开发者已经做过一次"闭眼修复"（v38 版本 knob）：在撤销跳转时检测"按下前音源是我们的、现在不是"，是则自动把音源请求回来，让暂停/续播机制自然续播。**但这个修复在我车上没生效**，所以需要拉日志看到底发生了什么。

## 四、我需要你（AI）带我做的事

### 目标
**复现问题并抓取车机日志**，通过日志确认：按 MEDIA 的那几秒里，音源表发生了什么变化、暂停键有没有发出、续播有没有被触发、音源有没有被拉回。

### 第一步：连接车机（请详细教我）

硬件连接方式：
1. 准备一根 **ENET 线**（宝马诊断线，一头是网线水晶头插笔记本，一头是 OBD 口插车的诊断座，淘宝几十块钱；或者直接网线插车机后面的网口也行）
2. 笔记本网线口 IP 设置为 **169.254.199.1**，子网掩码 255.255.0.0（或者让 AI 教我用 DHCP 自动获取也行，车机会分配）
3. 车机点火开关打开（不用着车），等车机完全启动
4. 车机 IP 是 **169.254.199.99**
5. 测试连通：Windows 笔记本上按 Win+R 输入 cmd 打开命令行，输入 `ping 169.254.199.99` 有回包就说明连上了

如果连不上，请教我排查（网线、IP 设置、防火墙等）。

### 第二步：用 SSH 连进车机（请详细教我）

车机已 root 并开了 SSH：
- 地址：`169.254.199.99`，端口 **22**
- 用户名：**root**
- 密码：**ts&SK412**

Windows 10/11 的 cmd 里直接有 ssh 命令：
```
ssh root@169.254.199.99
```
第一次会问 yes/no，输 yes。然后输密码（输入时屏幕不显示是正常的）。

注意：**车机是 QNX 系统不是 Linux**，很多常见命令没有（没有 head、sort、grep -o 等）。有的命令是：cat、ls、cp、mv、rm、pidin（代替 ps）、more。如果不确定某个命令有没有，先试一下。

### 第三步：复现问题并立刻抓日志（核心步骤）

1. 先插上 iPhone 连上 CarPlay，放一首歌，确认声音正常
2. 在车机上随便进入某个非 CarPlay 的界面（比如主菜单）
3. **按一下中控 MEDIA 键**——预期会看到跳到 CarPlay"正在播放"但音乐暂停不续播
4. **不要碰其他按键**，立刻在 SSH 里执行下面的命令把日志拷出来（或者先抓日志再碰车）：

需要抓的日志文件（按重要性排序）：

```
# ① 旋钮程序调试日志（最重要！记录音源切换、暂停/续播的每一步）
cat /var/opt/hmi/data/rw/NbtAndroidAutoRT/logs/knob-mode.log

# ② 旋钮主日志（在 RAM 里，重启会丢，所以要趁早）
cat /fs/ram3/nbt-aa-knob.log

# ③ 启动日志（确认 B 槽、f6 路线有没有生效）
cat /fs/ram3/nbt-aa-boot.log

# ④ 当前槽位确认
cat /var/opt/hmi/data/rw/NbtAndroidAutoRT/slot

# ⑤ B 槽启动脚本确认（应该有那两行 export）
cat /var/opt/hmi/data/rw/NbtAndroidAutoRT/slot-b/boot.sh | more
```

如果文件太长，可以用 `tail` 指令——但注意 **QNX 没有 tail 命令**！替代方法：把日志文件整个拷回笔记本看。拷文件方法：

```
# 在笔记本 cmd 里执行（不是 SSH 里面）：
scp root@169.254.199.99:/var/opt/hmi/data/rw/NbtAndroidAutoRT/logs/knob-mode.log C:\Users\%USERNAME%\Desktop\
scp root@169.254.199.99:/fs/ram3/nbt-aa-knob.log C:\Users\%USERNAME%\Desktop\
```
密码同样是 ts&SK412。拷到桌面后把文件内容贴给你（AI）。

### 第四步：教你（AI）怎么看日志

在 `knob-mode.log` 和 `nbt-aa-knob.log` 里，关键日志行长这样，请按下面的对照表分析按 MEDIA 前后几秒的日志：

| 日志特征 | 含义 |
|---|---|
| `[Source] XX -> YY` | 主音源从 XX 变成 YY（十六进制）。**f6 是我们的 CarPlay 音源**；01 附近是收音机；FC 是音乐收藏 |
| `SRC left prev=f6 s=... st=2 paused=1` | 音源离开 f6 时手机在放歌（st=2），系统判定需要暂停 |
| `PAUSE key sent` | 暂停键（127）已发给手机 |
| `SRC back prev=... s=...` | 音源回到了我们这边 |
| `RESUME armed` / `RESUME key sent` | 续播已安排/已发出 |
| `RESUME cancelled` | 续播被取消（重点看为什么） |
| `[Redirect] MEDIA: ...` | MEDIA 键重定向到手机的记录 |
| `[Redirect] iDrive jumped to screen ...` | iDrive 收到 MEDIA 后跳了自己的页面 |
| `[Redirect] source F6 lost to iDrive's jump: asking for it back` | **v38 修复生效的标志**——音源被拉回。如果日志里完全没有这行，说明修复逻辑没触发或者音源根本没被切走（那就要换方向查） |
| `[Knob] MEDIA ...` | 按键本身的事件 |

**分析重点**：
1. 按 MEDIA 的时刻附近，`[Source]` 行有没有变化？f6 变成了什么？如果没有变化——说明音源没被切走，暂停另有原因（假设错误，需要重新推理）
2. 有没有 `PAUSE key sent`？有的话是谁触发的
3. 有没有 `asking for it back`？有的话音源回来没有（后面有没有 f6 的 Source 行）
4. 有没有 `RESUME` 相关行

把你的分析告诉我，并给出下一步修复建议。

### 第五步：修复时可能用到的手段（供你参考）

- 车机配置文件目录：`/var/opt/hmi/data/rw/NbtAndroidAutoRT/`（重启不丢）
- RAM 运行目录：`/fs/ram3/`（重启丢）
- 改完文件后**绝不能在车机上运行 `/sbin/shutdown`**（会锁死主机只能拆电瓶！）。正确重启方法：笔记本上用 Python 脚本发 UDS 诊断重启指令，或者最简单——**熄火锁车等 5 分钟让车机休眠**，再重新打火
- 修改文件前**先备份原文件**（cp 一份加 .bak 后缀）
- 如果搞乱了，可以随时重新刷机：安装器下载 https://github.com/qq80782636/nbt-carplay-headunit-cn/releases/tag/v2026.12.12 ，先卸载→重启→再安装

## 五、重要安全提醒（AI 必须遵守）

1. **绝对不要让我在车机 SSH 里执行 `/sbin/shutdown`、`shutdown`、`reboot` 命令**——shutdown 会锁死主机！
2. 不要让我随便删除 NbtAndroidAutoRT 目录下的任何东西
3. 不要动 slot-a 目录下的文件（那是备用的保命槽）
4. 任何修改前先备份
5. 如果不确定，宁可只抓日志做分析，不要乱改

## 六、开始吧

请先带我完成第一步（连接车机），我每完成一步会告诉你结果，你再带我下一步。如果哪一步卡住了，请给我排查方法。
