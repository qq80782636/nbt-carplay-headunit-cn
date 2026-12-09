# AI 全程代劳提示词

> 全程几乎不用自己动手：把对应阶段的提示词复制发给能操作你电脑的 AI（Devin / Claude 等），AI 负责所有电脑操作。
> 你只需要做 AI 够不着的三件事：**插线、插U盘、上车按键**。

---

## 总提示词（推荐：一条发完，AI全程跟着走）

**复制以下全部内容发给 AI（从这里开始）**

---

请你帮我完成宝马 NBT 车机的 CarPlay 中文增强版安装全流程。我的电脑是 Windows，ENET 线和 U盘 我负责插拔，车上操作我来做，**所有电脑上的操作都由你完成**。每一步开始前告诉我该插什么，完成后验证再进行下一步。

**硬性安全红线（违反可能让车机变砖）**：
1. 绝对不要在车机上执行 `/sbin/shutdown`——会锁死主机，只能拆电瓶
2. 不要在车机上执行 `shutdown -S reboot` 或 `mmecli`
3. 不要 slay/KILL 车机上的 `nbt_decoder` 进程
4. 重启车机只能用诊断复位（对网关发 UDS 11 01）或安装器自带功能

**固定信息**：
- 车机地址 `169.254.199.99`，root 密码 `ts&SK412`
- 安装包项目地址：https://github.com/qq80782636/nbt-carplay-headunit-cn

**流程**：

【阶段1·解锁确认】先 ping `169.254.199.99` 并尝试 SSH（root/ts&SK412）。
- 能连上 → 跳过解锁，直接进入阶段3
- 连不上 → 执行阶段2帮我用U盘解锁

【阶段2·U盘解锁】帮我下载 HuTool2.6，生成 SSH 解锁补丁 bin 文件，改名为 UPD 开头+数字格式（如 UPD01000.bin），拷入我插上的U盘根目录。然后指导我：把U盘插到车上扶手箱USB口等30秒以上，再重启车机。之后重新验证 SSH 能否连上，连不上就换 UPD 数字重试。

【阶段3·安装 CarPlay】下载项目 Release 里的安装器（Windows用exe版，或者你直接用zip里的Python版 payload 手动安装也行），输入密码 `ts&SK412` 完成安装。

【阶段4·验证】安装完成后检查：车机多媒体菜单有没有 CarPlay 入口（问我，我去看）。
- 有 → 大功告成
- 没有 → 执行阶段5

【阶段5·改编码】帮我下载 BMWAiCoder 4.6，通过 ENET 连接车辆，给 HU_NBT 模块把 `A4A_REMOTE_APPS`、`REMOTE_HMI`、`CONNECTED_DRIVE` 三项改成 aktiv 并写入。改完让我再检查菜单。

遇到任何报错先停下来告诉我现象，不要自行尝试危险操作。

---

**复制结束**

---

## 分段提示词（想一步步来用这些）

### 只做安装（车机已解锁）

> 请帮我把宝马 NBT 的 CarPlay 中文增强版装到车上。ENET 线已直连车机（169.254.199.99），root 密码 ts&SK412。去 https://github.com/qq80782636/nbt-carplay-headunit-cn 下载安装器运行安装。红线：绝不执行 /sbin/shutdown，不杀 nbt_decoder，重启只用诊断复位。装完告诉我，我去车机多媒体菜单检查有没有 CarPlay 入口。

### 只做解锁（U盘法）

> 请帮我用U盘法解锁宝马 NBT 车机的 SSH。步骤：下载 HuTool2.6 → 生成 SSH 补丁 bin → 改名 UPD01000.bin → 拷入U盘根目录。准备好后告诉我，我拿去插车上USB口等30秒再重启车机，然后你验证能否SSH连上 169.254.199.99（root / ts&SK412）。连不上就换 UPD 数字重试。

### 只做编码（菜单不显示时）

> 请帮我用 BMWAiCoder 4.6 给宝马 HU_NBT 模块改三项编码：A4A_REMOTE_APPS、REMOTE_HMI、CONNECTED_DRIVE 都改 aktiv。ENET 线已连好，车通电。改前确认有备份，改完写入后告诉我。

### 只修倒车花屏（已刷原版 valinet/JayJay 12.08）

> 我的车刷的是原版 nbt-android-auto（valinet或JayJay的12.08版），倒车时间一长就花屏+主机重启。这是原版已知bug：倒挡画面保护只有1秒，倒车超过几秒后保护失效，摄像头关闭瞬间撞崩窗口服务器。请帮我修复：到 https://github.com/qq80782636/nbt-carplay-headunit-cn 的Release下载安装包，只取其中的 nbt_decoder 文件（已含倒车花屏修复，实车验证20+次），SSH上传到车机 /var/opt/hmi/data/rw/NbtAndroidAutoRT/ 覆盖同名文件（先备份原文件为 nbt_decoder.bak），然后诊断复位重启车机。车机地址169.254.199.99，root密码ts&SK412。红线：绝不执行 /sbin/shutdown，不杀运行中的 nbt_decoder（先传文件再复位，复位会自然重启进程）。

---
**首次使用前你自己只需要准备**：ENET线一根、U盘一个、车钥匙。其他全是AI的活。
