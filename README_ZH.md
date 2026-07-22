# 居家守护：USB 摄像头实时跌倒检测系统

本项目代码以 [MIT License](LICENSE) 开源。模型权重、训练数据、家庭录像和第三方数据集派生媒体不属于该代码许可证，也不会提交到公开仓库。

这是面向本地教学实验的两路实时系统：客厅和书房 USB 摄像头在 Windows 主机采集，RTX 4090 在 Docker Desktop / WSL2 中运行 full-frame VideoMAE，浏览器通过本机或私人网络复核事件。

首版采用已人工接受的策略：`pFall >= 0.90`、episode 持续至少 `1.0s`（0.5 秒步长下相当于 `.90 + 3`），每路报警冷却 30 秒。系统会保留报警前 15 秒和报警后 30 秒证据。客厅与书房不做跨路抑制，避免两个房间接近同时发生的真实事件被吞掉。它是辅助提醒，不是医疗器械，也不能替代人工确认或急救电话。

RTX 4090 真实 VideoMAE 文件流验收结果见 [`docs/qa/REAL_MODEL_QA_ZH.md`](docs/qa/REAL_MODEL_QA_ZH.md)。USB 自动发现与浏览器联调结果见 [`docs/qa/USB_AUTO_DISCOVERY_QA_ZH.md`](docs/qa/USB_AUTO_DISCOVERY_QA_ZH.md)，当前 Docker 和 ntfy 部署实测见 [`docs/qa/LOCAL_DEPLOYMENT_QA_ZH.md`](docs/qa/LOCAL_DEPLOYMENT_QA_ZH.md)。当前机器未检测到实体 USB 摄像头，所以现场 USB 验收步骤仍需在接入设备后执行。

## 架构与安全边界

```mermaid
flowchart LR
    C1["客厅 USB 摄像头"] --> B["Windows FFmpeg 摄像头桥"]
    C2["书房 USB 摄像头"] --> B
    B -->|"认证 RTSP cam1 / cam2"| M["MediaMTX 容器"]
    M --> I["VideoMAE GPU 推理容器"]
    I --> D["本地事件库与录像"]
    I --> N["ntfy / Telegram / Webhook"]
    D --> W["React 复核台"]
    W --> T["Tailscale Serve 私人 HTTPS"]
    T --> P["家属手机 / Mac"]
```

- Docker Desktop 在 Windows 上只通过 WSL2 backend 支持 NVIDIA GPU；官方验证命令和前置条件见 [Docker GPU 支持](https://docs.docker.com/desktop/features/gpu/)。
- Docker Desktop 不支持直接 USB passthrough；USB/IP 还存在设备、驱动和重启恢复差异，因而正式链路由 Windows FFmpeg 持有 USB 摄像头。见 [Docker USB FAQ](https://docs.docker.com/desktop/troubleshoot-and-support/faqs/general/#can-i-pass-through-a-usb-device-to-a-container)。
- Web 只发布到 `127.0.0.1`。不得做路由器端口转发，也不得把 Docker daemon 或事件目录直接暴露到公网。
- VideoMAE 权重以只读方式挂载；事件、SQLite 和证据视频只写入 `DATA_DIR`。

## 1. Windows + RTX 4090 部署

### 前置条件

1. Windows 11、最新 NVIDIA Windows 驱动、最新 WSL2 kernel、Docker Desktop WSL2 backend。
2. PowerShell 5.1 或 7。
3. Windows 版 FFmpeg，并确保 `ffmpeg.exe` 在 `PATH` 中。
4. 两个 USB 摄像头。首次配对时建议先插客厅、确认后再插书房；完成持久化绑定后，日常拔插顺序不再影响房间映射。

先验证环境：

```powershell
wsl --update
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
ffmpeg -version
```

Docker Compose 的 GPU 预留使用 `driver: nvidia`、`count: 1` 和必填的 `capabilities: [gpu]`，与 [Docker Compose GPU 官方规范](https://docs.docker.com/compose/how-tos/gpu-support/)一致。

### 配置

在本目录执行：

```powershell
Copy-Item .env.example .env
notepad .env
New-Item -ItemType Directory -Force .\runtime-data | Out-Null
New-Item -ItemType Directory -Force .\runtime-camera-bridge\public | Out-Null
```

必须修改：

- `RTSP_PUBLISH_PASSWORD`、`RTSP_READ_PASSWORD`：使用不同的长随机字母数字值，不要使用 `@`、`:`、`/` 等 URL 保留字符。
- `FALL_GUARD_ADMIN_PASSWORD`：家属复核台登录密码；不要与 RTSP、ntfy 或 Windows 密码复用。
- `FALL_GUARD_SECRET_KEY`：至少 32 个随机字符，用于签名会话 Cookie；修改后现有登录会话会失效。
- `MODEL_DIR`：默认指向现有 `videomae_fall7` checkpoint；目录内应有 `config.json`、`preprocessor_config.json` 和 `model.safetensors`。
- `DATA_DIR`：本地事件目录。请放在有足够空间的磁盘，首版保留 30 天。

USB 摄像头默认自动发现，`FALL_GUARD_CAMERA1_DEVICE` 和 `FALL_GUARD_CAMERA2_DEVICE` 应保持为空。只有需要人工覆盖自动配对时才填写设备的完整 DirectShow 友好名或 alternative name。OBS、ToDesk、WebcastMate、NextHuman 等软件摄像头默认不会进入客厅/书房通道。

真实 `.env` 含登录、摄像头、RTSP、Telegram 和通知凭据，不能提交到 Git、聊天记录或截图。本机通过 `http://127.0.0.1:8080` 调试时保持 `FALL_GUARD_COOKIE_SECURE=false`；确定只经 HTTPS 的 Tailscale Serve/Cloudflare Access 打开后再改为 `true`。

### 自动发现与首次房间配对

```powershell
.\scripts\camera_bridge.ps1 -ListDevices
.\scripts\camera_bridge.ps1 -ListOptionsFor "摄像头的完整 DirectShow 名称"
```

`-ListDevices` 会同时显示设备类型与是否符合自动绑定条件。实体 USB 使用 DirectShow 的稳定 alternative name 绑定，而不是易漂移的摄像头索引，因此同型号设备也不会在日常重插后互换。第一次为空系统时：

1. 先插入放在客厅的摄像头，等待网页“摄像机”页显示 `cam1 / 客厅 · 已绑定`；
2. 再插入书房摄像头，确认显示 `cam2 / 书房 · 已绑定`；
3. 此后 watcher 会记住两只设备。拔出时显示“等待重新插入”，原设备重插后自动恢复原房间；陌生设备不会顶替已有但暂时缺失的绑定。

若首次启动时两只外观相同的摄像头已经同时连接，系统无法仅凭画面判断哪只位于哪个房间；请在网页核对映射，必要时用两个显式设备变量覆盖。第二条命令会列出设备支持的分辨率、帧率和像素格式。如果默认 `1280x720@15` 不支持，请修改 `.env`。

### 启动容器和摄像头桥

先验证 Compose，再构建并启动：

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d --build
docker compose --env-file .env ps
```

先做不会打开摄像头或启动 FFmpeg 推流的单次扫描；输出中的 RTSP 密码会被遮蔽：

```powershell
.\scripts\start_camera_bridge.ps1 -DryRun
```

确认后运行两路桥：

```powershell
.\scripts\start_camera_bridge.ps1
```

watcher 每 3 秒重新枚举一次实体 USB。设备出现后自动启动对应 FFmpeg；拔出、FFmpeg 异常退出或约 20 秒没有视频进度时只重启受影响的一路，并指数退避到最多 30 秒。按 `Ctrl+C` 停止全部。可以先启动桥或先启动 Docker/MediaMTX：若 RTSP 暂不可用，桥会保持等待并重试。公开心跳写入 `runtime-camera-bridge/public/bridge-status.json`，Docker 后端只读该目录；原始硬件绑定和脱敏日志位于 `runtime-camera-bridge/private`，不会通过 API 返回。

完成实际摄像头试跑后，可注册为“当前用户登录时”自动启动的隐藏计划任务。DirectShow 摄像头依赖交互式用户会话，因此这里不使用 LocalSystem 服务：

```powershell
.\scripts\install_camera_bridge_task.ps1 -WhatIf
.\scripts\install_camera_bridge_task.ps1
# 删除时：.\scripts\install_camera_bridge_task.ps1 -Uninstall
```

安装脚本使用当前普通用户权限并立即启动 watcher；之后每次登录自动恢复。DirectShow 依赖交互式用户会话：锁屏期间可继续运行，但用户登出后不能保证采集。Docker Desktop 也需要已配置为登录后启动。

本地打开：<http://127.0.0.1:8080>。

### RTSP 防火墙

`8554/tcp` 默认只发布到 `127.0.0.1`，供同一台 Windows 主机上的 FFmpeg 使用。MediaMTX 同时要求 publisher/reader 两套凭据，但 RTSP Basic 本身不加密，因此还必须满足：

- 不在路由器上转发 8554；
- Windows Defender 防火墙禁止不可信网络访问 8554；
- 机器只在可信家庭 LAN 使用；
- 保持默认 `RTSP_BIND_IP=127.0.0.1`；只有特定 Docker Desktop 网络配置下 loopback 无法发布时才改成 `0.0.0.0`，并立即用 Windows Defender 防火墙限制；
- 不把含密码的 FFmpeg 进程命令行或 `.env` 截图发给别人。

Docker 未指定发布 IP 时会绑定所有接口，可能绕过部分主机防火墙预期；相关行为见 [Docker 端口发布官方说明](https://docs.docker.com/reference/cli/docker/container/run/#publish-or-expose-port-p---expose)。

## 2. 远程检查真实情况

### 首选：Tailscale Serve

在 4090 主机和家属手机/Mac 上安装 Tailscale，所有设备加入同一个私人 tailnet。不要使用 Funnel；Funnel 是公网入口。

```powershell
tailscale serve --bg localhost:8080
tailscale serve --https=8443 --bg localhost:2586
tailscale serve status
```

Serve 自动提供 HTTPS，`--bg` 配置会在设备或 Tailscale 重启后恢复。详见 [Tailscale Serve 官方文档](https://tailscale.com/docs/reference/tailscale-cli/serve)。在 tailnet policy 中只授权指定家属访问守护主机；新策略优先使用默认拒绝的 [Tailscale Grants](https://tailscale.com/docs/reference/syntax/policy-file#grants)。

把 `.env` 中以下地址改成 `tailscale serve status` 显示的实际 HTTPS 地址，然后重启 backend：

```dotenv
FALL_GUARD_PUBLIC_BASE_URL=https://你的设备名.你的tailnet.ts.net
NTFY_BASE_URL=https://你的设备名.你的tailnet.ts.net:8443
```

```powershell
docker compose --env-file .env up -d backend ntfy
```

一次报警应打开单个事件页，页面显示报警前后录像、一张当前现场快照、pFall 时间线、摄像头状态，并提供“确认跌倒 / 可接受的异常快速动作 / 误报警”反馈。只有用户点击“打开实时画面”后才加载 MJPEG 实时流，避免长期把直播视频传到远端。

### 无法安装 Tailscale 时：Cloudflare Tunnel + Access

Cloudflare Tunnel 由本机发起 outbound-only 连接，无需开放家庭入站端口；但必须先创建 Access 应用、允许名单和 MFA，再创建公开 hostname。若先建 Tunnel 而没有 Access，应用可能对整个互联网可见。参见 [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/) 和 [Cloudflare Access 自托管应用](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)。

这条路径需要域名，流量经过第三方网络，在部分网络环境下也可能不稳定，因此只作为第二选择。

## 3. 报警通道

### ntfy：默认、本地优先

Compose 已包含自托管 ntfy，端口只绑定 `127.0.0.1:2586`，并设置 `auth-default-access=deny-all`。首次启动后创建一个家属用户和一个只写 notifier：

```powershell
docker compose --env-file .env exec ntfy ntfy user add family
docker compose --env-file .env exec ntfy ntfy access family fall-guard-alerts ro
docker compose --env-file .env exec ntfy ntfy user add notifier
docker compose --env-file .env exec ntfy ntfy access notifier fall-guard-alerts wo
docker compose --env-file .env exec ntfy ntfy token add notifier
```

把最后生成的 token 写入 `FALL_GUARD_NTFY_TOKEN`，重启 backend。手机 ntfy App 使用 `family` 登录并订阅 `fall-guard-alerts`。通知只发房间、时间、分数和“查看现场”链接，截图与完整录像继续保留在本机复核台，避免默认外传。ntfy 也支持 [附件](https://docs.ntfy.sh/publish/#attachments) 和 [操作按钮](https://docs.ntfy.sh/publish/#action-buttons)，但首版没有启用附件上传。

iPhone 的自托管即时推送需要 `NTFY_UPSTREAM_BASE_URL=https://ntfy.sh`；上游收到的是 poll request，而不是事件正文，具体流程见 [ntfy iOS 官方说明](https://docs.ntfy.sh/config/#ios-instant-notifications)。如果不接受任何上游依赖，可留空，但 iOS 后台通知可能延迟很久。

### Telegram：可选快捷通道

设置 `FALL_GUARD_TELEGRAM_BOT_TOKEN` 和 `FALL_GUARD_TELEGRAM_CHAT_ID` 后启用。首版只发送文字和 Tailscale 事件链接；图片或完整视频上传会进入 Telegram 云端，因此没有默认开启。Bot token 只能放在 `.env`，泄漏后立即通过 BotFather 吊销。Telegram Bot API 支持 [sendPhoto/sendVideo](https://core.telegram.org/bots/api#sendvideo)，但网络可达性和隐私均弱于本地 ntfy。

### Webhook：对接家庭自动化或邮件网关

设置 `FALL_GUARD_WEBHOOK_URL` 后，后端以 JSON POST 发送事件 ID、房间、时间、分数、状态和复核链接。接收端必须使用 HTTPS、鉴权、幂等 event ID，并限制重试。邮件建议通过该 webhook 作为备用和每日健康摘要，不应作为唯一即时报警。

## 4. 故障与隐私流程

- 摄像头离线、画面冻结、推理停止、磁盘不足和通知失败是“系统故障”，不能伪装成“没有跌倒”。
- 摄像头桥负责采集进程重启；backend 负责帧时间、模型心跳、磁盘和通知投递状态；前端分别显示这些状态。
- ntfy、Telegram、webhook 中凡已配置的通道都会独立投递；失败按 `0/5/30` 秒进行最多三次有限重试，每次结果都写入事件数据库。不要只配置一个自己无法稳定接收的通道。
- 默认只留事件证据，不长期保存正常活动原始视频；证据到 `FALL_GUARD_RETENTION_DAYS` 后删除。
- 远程通知不默认携带完整视频；远程直播按需加载；家属账号按最小权限授权。
- checkpoint 来源许可为 CC-BY-NC-4.0，本系统仅用于本地非商业教学实验。

## 5. Ubuntu / `/dev/video*` 备选

若以后改为原生 Ubuntu，USB 摄像头可直接进入非特权采集容器：

```yaml
services:
  camera1:
    devices:
      - /dev/video0:/dev/video0
  camera2:
    devices:
      - /dev/video1:/dev/video1
```

采集命令把输入改为 `-f v4l2 -i /dev/video0`，目标仍是 `rtsp://publisher:password@mediamtx:8554/cam1`。不要为了摄像头使用 `privileged: true`；Docker 官方的 [`--device` 说明](https://docs.docker.com/reference/cli/docker/container/run/#add-host-device-to-container---device)允许只授予指定设备。GPU 主机按 [NVIDIA Container Toolkit 安装指南](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)配置。

设备号可能在重启后变化，正式部署应创建 udev 稳定别名或按 USB serial 匹配，而不是永久假设 `/dev/video0`。

## 6. 检查与排错

```powershell
docker compose --env-file .env ps
docker compose --env-file .env logs --tail 200 mediamtx backend frontend ntfy
docker compose --env-file .env exec backend python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
Invoke-WebRequest http://127.0.0.1:8080/healthz
```

用 reader 凭据验证两路 RTSP；命令会进入 shell history，测试后请清除或改用临时终端：

```powershell
ffprobe -rtsp_transport tcp "rtsp://READER:PASSWORD@127.0.0.1:8554/cam1"
ffprobe -rtsp_transport tcp "rtsp://READER:PASSWORD@127.0.0.1:8554/cam2"
```

常见判断顺序：

1. `camera_bridge` 是否反复退出：先核对设备名和支持模式。
2. MediaMTX 是否出现 publisher ready：核对 RTSP publisher 凭据和 8554 端口。
3. backend 是否读到最新帧：核对 reader 凭据、RTSP URL 和 frame timestamp。
4. `torch.cuda.is_available()` 是否为 `True`：核对 WSL2、驱动和 Docker GPU 设置。
5. 事件已生成但未通知：检查 ntfy token/ACL、Telegram token、webhook 状态和投递日志。
