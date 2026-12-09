# AI 辅助安装提示词

> 不会用命令行？把下面这段话原样发给你的 AI 助手（Devin / Claude / ChatGPT 等能操作电脑的 AI），让它帮你装。
> 你只需要：插好 ENET 线、车通电、把安装包下载解压到电脑上。

---

## 复制以下全部内容发给 AI（从这里开始）

请帮我把宝马 NBT 主机的 CarPlay 中文增强版安装到我的车上。安装包已解压在本机，里面有 `nbt_aa_installer.py` 和 `payload` 目录。请你全程操作，我只需要在必要时输入密码。

**环境**：
- 我的电脑用 ENET 网线直连车机（不过路由器），车机地址固定是 `169.254.199.99`
- 车已通电，车机已完全启动
- 车机 root 密码：`ts&SK412`（NBT 通用，论坛公开）

**严格遵守的安全红线**：
1. **绝对不要在车机上执行 `/sbin/shutdown`**——会导致主机锁死，只能拆电瓶恢复！
2. 不要在车机上执行 `shutdown -S reboot` 或 `mmecli`
3. 不要 slay/KILL 车机上正在运行的 `nbt_decoder` 进程（会触发重启）
4. 需要重启车机时，用诊断复位（对网关 169.254.116.8 发 UDS 11 01）或安装器自带的 Restart 功能

**安装步骤**：
1. 先 ping 通 169.254.199.99 确认 ENET 连接正常
2. 优先方式：直接运行 `python nbt_aa_installer.py`（没有 python3 就先装 python3 和 `pip install paramiko`）
3. 如果安装器跑不通，用手动方式：SSH 连接 `root@169.254.199.99`，按 payload/manifest.json 里的清单把文件逐个 scp 到 `/var/opt/hmi/data/rw/NbtAndroidAutoRT/`（写前 `mount -uw /fs/sda0`），plugin 目录解压到 `/var/opt/hmi/data/rw/Plugins/NbtAndroidAuto`
4. 装完用诊断复位重启车机
5. 验证：车机"多媒体"菜单里出现 CarPlay 入口即成功

遇到任何报错先停下来告诉我，不要自行尝试危险操作。

## 复制结束（到这里为止）

---

**首次使用前的准备（你自己做一次就行）**：
1. 车机解锁 SSH（用 FeatureInstaller 或 Bimmerfest 教程，只需做一次）
2. （多数车不用做）如装完菜单不显示CarPlay入口，再用 AiCoder或BimmerCode 开通 HU_NBT 三项编码：`A4A_REMOTE_APPS` / `REMOTE_HMI` / `CONNECTED_DRIVE`
