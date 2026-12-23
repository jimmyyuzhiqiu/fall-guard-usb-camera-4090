# 居家守护：USB 摄像头实时跌倒检测系统

本项目代码以 [MIT License](LICENSE) 开源。模型权重、训练数据、家庭录像和第三方数据集派生媒体不属于该代码许可证，也不会提交到公开仓库。

这是面向本地教学实验的两路实时系统：客厅和书房 USB 摄像头在 Windows 主机采集，RTX 4090 在 Docker Desktop / WSL2 中运行 full-frame VideoMAE，浏览器通过本机或私人网络复核事件。

首版采用已人工接受的策略：`pFall >= 0.90`、episode 持续至少 `1.0s`（0.5 秒步长下相当于 `.90 + 3`），每路报警冷却 30 秒。系统会保留报警前 15 秒和报警后 30 秒证据。客厅与书房不做跨路抑制，避免两个房间接近同时发生的真实事件被吞掉。它是辅助提醒，不是医疗器械，也不能替代人工确认或急救电话。

RTX 4090 真实 VideoMAE 文件流验收结果见 [`docs/qa/REAL_MODEL_QA_ZH.md`](docs/qa/REAL_MODEL_QA_ZH.md)。USB 自动发现与浏览器联调结果见 [`docs/qa/USB_AUTO_DISCOVERY_QA_ZH.md`](docs/qa/USB_AUTO_DISCOVERY_QA_ZH.md)，本机 Docker 与 ntfy 验收见 [`docs/qa/LOCAL_DEPLOYMENT_QA_ZH.md`](docs/qa/LOCAL_DEPLOYMENT_QA_ZH.md)，Cloudflare 与 Bark 部署见 [`docs/qa/BARK_DEPLOYMENT_QA_ZH.md`](docs/qa/BARK_DEPLOYMENT_QA_ZH.md)。当前机器已完成两只实体 USB 摄像头的自动绑定、并行推流、后端读取、VideoMAE 推理和截图现场验收；拔插与重启恢复仍需继续做长时间复核。

## 架构与安全边界

```mermaid
flowchart LR
    C1["客厅 USB 摄像头"] --> B["Windows FFmpeg 摄像头桥"]
    C2["书房 USB 摄像头"] --> B
    B -->|"认证 RTSP cam1 / cam2"| M["MediaMTX 容器"]
    M --> I["VideoMAE GPU 推理容器"]
    I --> D["本地事件库与录像"]
    I --> K["自托管 Bark（iPhone 主报警）"]
    I --> N["自托管 ntfy（历史/备用）"]
    I --> O["可选 Telegram / Webhook"]
    D --> W["React 复核台"]
    W --> T["Cloudflare Tunnel"]
    N --> T
    T --> A["guard：Cloudflare Access"]
    T --> Q["notify：ntfy 登录与 ACL"]
    T --> R["bark：手机注册 + Basic Auth 推送"]
    A --> P["家属手机 / Mac"]
    Q --> P
```

- Docker Desktop 在 Windows 上只通过 WSL2 backend 支持 NVIDIA GPU；官方验证命令和前置条件见 [Docker GPU 支持](https://docs.docker.com/desktop/features/gpu/)。
- Docker Desktop 不支持直接 USB passthrough；USB/IP 还存在设备、驱动和重启恢复差异，因而正式链路由 Windows FFmpeg 持有 USB 摄像头。见 [Docker USB FAQ](https://docs.docker.com/desktop/troubleshoot-and-support/faqs/general/#can-i-pass-through-a-usb-device-to-a-container)。
- Web 只发布到 `127.0.0.1`。不得做路由器端口转发，也不得把 Docker daemon 或事件目录直接暴露到公网。
- VideoMAE 权重以只读方式挂载；事件、SQLite 和证据视频只写入 `DATA_DIR`。

## 1. Windows + RTX 4090 部署

从 [GitHub Releases](https://github.com/jimmyyuzhiqiu/fall-guard-usb-camera-4090/releases) 下载部署 ZIP 和同版本的 `SHA256SUMS.txt`。可用 PowerShell `Get-FileHash -Algorithm SHA256 <ZIP文件名>` 核对摘要。解压后在含 `docker-compose.yml` 的目录执行本节命令，Docker 会在目标机器上构建前端和后端镜像。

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

<a id="model-weights"></a>

### 获取 VideoMAE 模型权重

下载 [Hugging Face 上实测的 VideoMAE checkpoint](https://huggingface.co/yadvender12/videomae-base-finetuned-kinetics-finetuned-fall-detect/tree/0468eaca8465f45e26c365bafbee4348bceafb0d)。这是针对跌倒分类微调的七分类模型，上游标注 CC BY-NC 4.0，源码的 MIT 许可不适用于权重。详见 [第三方许可与来源](THIRD_PARTY.md)。

在解压后的项目根目录运行以下 PowerShell 命令（需要 Python）。也可以从上面的固定版本页面手动下载同名的三个文件。

```powershell
py -m pip install --upgrade huggingface_hub
py -c "from huggingface_hub import snapshot_download; snapshot_download('yadvender12/videomae-base-finetuned-kinetics-finetuned-fall-detect', revision='0468eaca8465f45e26c365bafbee4348bceafb0d', allow_patterns=['config.json', 'preprocessor_config.json', 'model.safetensors'], local_dir='models/videomae_fall7')"
$modelHash = (Get-FileHash -Algorithm SHA256 .\models\videomae_fall7\model.safetensors).Hash
if ($modelHash -ne 'a0282d783ef616ac0bdf2cd1256bfee6b94c4bea33c1a2ad1b5061be6dfae47b') {
    throw 'VideoMAE checkpoint SHA-256 mismatch'
}
```

已有实验权重的用户可以直接把 `MODEL_DIR` 指向包含这三个文件的现有目录，无需重复下载。模型以只读方式挂载，GPU 推理在本机完成。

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
- `MODEL_DIR`：沿用模板中的 `./models/videomae_fall7`，或填入已有 checkpoint 目录。
- `BARK_SERVER_BASIC_AUTH_PASSWORD`：必填，使用独立随机密码。启用 Bark 投递时，将相同密码填入 `FALL_GUARD_BARK_PASSWORD`，并确保两处用户名匹配。尚未绑定手机时，设备键保持为空。
- `DATA_DIR`：本地事件目录。请放在有足够空间的磁盘，首版保留 30 天。

USB 摄像头默认自动发现，`FALL_GUARD_CAMERA1_DEVICE` 和 `FALL_GUARD_CAMERA2_DEVICE` 应保持为空。只有需要人工覆盖自动配对时才填写设备的完整 DirectShow 友好名或 alternative name。OBS、ToDesk、WebcastMate、NextHuman 等软件摄像头默认不会进入客厅/书房通道。

真实 `.env` 含登录、摄像头、RTSP、Cloudflare、Telegram 和通知凭据，不能提交到 Git、聊天记录或截图。经 Cloudflare HTTPS 正式访问时设置 `FALL_GUARD_COOKIE_SECURE=true`；只有完全断开公网入口、临时使用 `http://127.0.0.1:8080` 排错时才改为 `false`，之后立即恢复。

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

`FALL_GUARD_CAMERA_INPUT_FORMAT=auto` 是 USB 即插即用的默认值：每只 DirectShow 设备分别协商自己支持的输入模式，桥接输出再按 `FALL_GUARD_CAMERA_FPS` 统一帧率。只有两只摄像头都明确支持相同的分辨率和帧率时，才改成 `fixed` 并使用 `FALL_GUARD_CAMERA_WIDTH/HEIGHT/FPS` 强制输入格式。

若两只摄像头共用 USB 2.0 控制器并出现同时 I/O 中断，可用 `FALL_GUARD_CAMERA1_*`、`FALL_GUARD_CAMERA2_*` 设置各房间的输入 codec/pixel format/width/height/fps。单路的 width、height、fps 必须一起填写，codec 或 pixel format 必须来自 `-ListOptionsFor` 的实际输出。优先把摄像头移到不同的主板 USB 控制器；降低分辨率只是带宽不足时的保底方案。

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

watcher 每 3 秒检查运行状态和 Windows PnP 设备签名；稳定采集中不会反复调用 DirectShow 枚举，避免部分 UVC 驱动被枚举打断。只有设备变化或采集进程退出时才重新解析 DirectShow。设备出现后自动启动对应 FFmpeg；拔出、FFmpeg 异常退出或约 20 秒没有视频进度时只重启受影响的一路，并指数退避到最多 30 秒。按 `Ctrl+C` 停止全部。可以先启动桥或先启动 Docker/MediaMTX：若 RTSP 暂不可用，桥会保持等待并重试。公开心跳写入 `runtime-camera-bridge/public/bridge-status.json`，Docker 后端只读该目录；原始硬件绑定和脱敏日志位于 `runtime-camera-bridge/private`，不会通过 API 返回。

完成实际摄像头试跑后，可注册为“当前用户登录时”自动启动的隐藏计划任务。DirectShow 摄像头依赖交互式用户会话，因此这里不使用 LocalSystem 服务：

```powershell
.\scripts\install_camera_bridge_task.ps1 -WhatIf
.\scripts\install_camera_bridge_task.ps1
# 删除时：.\scripts\install_camera_bridge_task.ps1 -Uninstall
```

安装脚本使用当前普通用户权限并立即启动 watcher；之后每次登录自动恢复。DirectShow 依赖交互式用户会话：锁屏期间可继续运行，但用户登出后不能保证采集。Docker Desktop 也需要已配置为登录后启动。

本地打开：<http://127.0.0.1:8080>。通过 `/api/health` 检查 `engine.ready` 为 `true` 且 `engine.device` 为 `cuda:0`，再核对网页上的两个房间和真实画面。首页约 10 FPS 的 MJPEG 预览与模型采样分别运行。最近六分钟的色条来自进程内的推理分数，灰色表示无数据，黄色表示该区间曾达到阈值。达到完整报警条件后才生成事件录像。

停止时，在前台桥接窗口按 `Ctrl+C`，或停止已安装的计划任务，然后执行：

```powershell
Stop-ScheduledTask -TaskName FallGuard-CameraBridge  # 只在已安装任务时执行
docker compose --profile cloudflare --env-file .env stop
```

### RTSP 防火墙

`8554/tcp` 默认只发布到 `127.0.0.1`，供同一台 Windows 主机上的 FFmpeg 使用。MediaMTX 同时要求 publisher/reader 两套凭据，但 RTSP Basic 本身不加密，因此还必须满足：

- 不在路由器上转发 8554；
- Windows Defender 防火墙禁止不可信网络访问 8554；
- 机器只在可信家庭 LAN 使用；
- 保持默认 `RTSP_BIND_IP=127.0.0.1`；只有特定 Docker Desktop 网络配置下 loopback 无法发布时才改成 `0.0.0.0`，并立即用 Windows Defender 防火墙限制；
- 不把含密码的 FFmpeg 进程命令行或 `.env` 截图发给别人。

Docker 未指定发布 IP 时会绑定所有接口，可能绕过部分主机防火墙预期；相关行为见 [Docker 端口发布官方说明](https://docs.docker.com/reference/cli/docker/container/run/#publish-or-expose-port-p---expose)。

## 2. 远程检查真实情况

### 当前方案：Cloudflare Tunnel + Access

Cloudflare Tunnel 由 4090 主机主动建立出站连接，无需在家庭路由器开放入站端口。远程入口各有独立的认证边界：

- `guard.example.com` 指向 `frontend:8080`，必须先创建 Cloudflare Access 自托管应用、家属允许名单和 OTP/MFA 策略，再创建 DNS/公开 hostname。Tunnel 配置还会在源站侧校验 Access token。
- `notify.example.com` 指向 `ntfy-proxy:8080`，再转发到 `ntfy:80`。代理会把公网 HTTP 强制 301 到 HTTPS。ntfy 手机 App 无法完成浏览器式 Access 登录，因此这个 hostname 不套交互式 Access；它依靠 HTTPS、`auth-default-access=deny-all`、强密码和 topic 最小权限 ACL。匿名读取和发布都必须被拒绝。
- `bark.example.com` 是可选的 Bark App 注册入口，指向 `bark:8080`。在模板中启用对应 ingress，并添加该 hostname 的 DNS 记录。保留 Bark Server Basic Auth 并验证匿名推送被拒绝。

先在 Cloudflare 控制台创建 Access 应用和策略，再创建专用 Tunnel 与所需的代理 CNAME。随后在仓库中准备只读配置，真实 Tunnel 凭据 JSON 必须放在 Git 仓库之外：

```powershell
New-Item -ItemType Directory -Force .\runtime-cloudflared | Out-Null
Copy-Item .\deploy\cloudflared\config.example.yml .\runtime-cloudflared\config.yml
notepad .\runtime-cloudflared\config.yml
```

把示例域名替换为自己的域名，并在 `.env` 设置：

```dotenv
FALL_GUARD_COOKIE_SECURE=true
FALL_GUARD_PUBLIC_BASE_URL=https://guard.example.com
NTFY_BASE_URL=https://notify.example.com
NTFY_BEHIND_PROXY=true
CLOUDFLARE_TUNNEL_CONFIG_PATH=./runtime-cloudflared/config.yml
CLOUDFLARE_TUNNEL_CREDENTIALS_PATH=C:/安全目录/你的-tunnel-credentials.json
```

`FALL_GUARD_NTFY_URL=http://ntfy` 是 backend 到 ntfy 的 Docker 内网地址，应保持不变；只有 `NTFY_BASE_URL` 使用手机可访问的公网 HTTPS 地址。启动基础服务和 Cloudflare profile：

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d --build
docker compose --profile cloudflare --env-file .env up -d cloudflared
docker compose --profile cloudflare --env-file .env logs --tail 100 cloudflared
```

验收时，未登录访问 dashboard 必须跳到 Access；ntfy 的 HTTP 地址必须 301 到 HTTPS，`/v1/health` 可以公开返回健康状态，但匿名读取或发布 `fall-guard-alerts` 必须返回 `401` 或 `403`。完成 Access 后还要经过 Fall Guard 自身登录，两层认证用途不同。一次报警应打开单个事件页，页面显示报警前后录像、一张当前现场快照、pFall 时间线、摄像头状态，并提供“确认跌倒 / 可接受的异常快速动作 / 误报警”反馈。监控首页会加载在线摄像头的 MJPEG 预览，远程复核事件后可关闭页面以停止占用直播带宽。

Cloudflare 的操作原理和应用保护方式见 [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/) 与 [Cloudflare Access 自托管应用](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)。

### 备选：Tailscale Serve

若不使用公网域名，可在 4090 主机和家属设备加入同一个私人 tailnet，并使用 Tailscale Serve。不要使用 Funnel。当前 ntfy 本机端口是 `25860`：

```powershell
tailscale serve --bg localhost:8080
tailscale serve --https=8443 --bg localhost:25860
tailscale serve status
```

把 `FALL_GUARD_PUBLIC_BASE_URL` 和 `NTFY_BASE_URL` 改成 `tailscale serve status` 显示的 HTTPS 地址，并保持默认拒绝的 tailnet policy。详见 [Tailscale Serve 官方文档](https://tailscale.com/docs/reference/tailscale-cli/serve)。

## 3. 报警通道

### Bark：iPhone 主报警通道

Compose 固定使用 `ghcr.io/finb/bark-server:v2.3.5`，设备映射保存在 Docker volume，后端通过 Docker 内网 `http://bark:8080/push` 投递。公网只为 Bark App 注册开放 `https://bark.example.com`；`/push` 使用单独的 Basic Auth，设备键只保存在未提交的 `.env` 和 Bark 数据卷中。

手机 Bark 中添加自定义服务器 `https://bark.example.com`。注册后把设备键填入 `FALL_GUARD_BARK_DEVICE_KEY`，重建 backend。跌倒报警默认使用 `timeSensitive` 等级，并附带受 Cloudflare Access 和 Fall Guard 登录保护的复核链接。不要把 Bark 设备键、完整推送 URL或 Basic Auth 凭据发到聊天、截图或 Git。

### ntfy：历史查看与备用

Compose 已包含自托管 ntfy，本机管理端口只绑定 `127.0.0.1:25860`，并设置 `auth-default-access=deny-all`。首次启动后创建一个家属用户和一个只写 notifier：

```powershell
docker compose --env-file .env exec ntfy ntfy user add family
docker compose --env-file .env exec ntfy ntfy access family fall-guard-alerts ro
docker compose --env-file .env exec ntfy ntfy user add notifier
docker compose --env-file .env exec ntfy ntfy access notifier fall-guard-alerts wo
docker compose --env-file .env exec ntfy ntfy token add notifier
```

把最后生成的 token 写入 `FALL_GUARD_NTFY_TOKEN`，执行 `docker compose --env-file .env up -d --no-deps backend` 应用环境变量。手机端按以下方式接入：

1. 安装 ntfy App 并允许系统通知。
2. 添加自定义服务器 `https://notify.example.com`，使用 `family` 和创建用户时设置的密码登录。
3. 在该服务器订阅 topic `fall-guard-alerts`；不要在默认 `ntfy.sh` 服务器上创建同名订阅。
4. 在网页“通知”页发送测试通知，确认锁屏和后台状态都能收到，再把它视为可用报警通道。

通知只发房间、时间、分数和“查看现场”链接，截图与完整录像继续保留在受认证的本机复核台，避免默认外传。ntfy 也支持 [附件](https://docs.ntfy.sh/publish/#attachments) 和 [操作按钮](https://docs.ntfy.sh/publish/#action-buttons)，但首版没有启用附件上传。

iPhone 的自托管即时推送需要 `NTFY_UPSTREAM_BASE_URL=https://ntfy.sh`；上游收到的是 poll request，而不是事件正文，具体流程见 [ntfy iOS 官方说明](https://docs.ntfy.sh/config/#ios-instant-notifications)。如果不接受任何上游依赖，可留空，但 iOS 后台通知可能延迟很久。

### Telegram：可选快捷通道

设置 `FALL_GUARD_TELEGRAM_BOT_TOKEN` 和 `FALL_GUARD_TELEGRAM_CHAT_ID` 后启用。首版只发送文字和 `FALL_GUARD_PUBLIC_BASE_URL` 指向的受认证事件链接；图片或完整视频上传会进入 Telegram 云端，因此没有默认开启。Bot token 只能放在 `.env`，泄漏后立即通过 BotFather 吊销。Telegram Bot API 支持 [sendPhoto/sendVideo](https://core.telegram.org/bots/api#sendvideo)，但网络可达性和隐私均弱于本地 ntfy。

### Webhook：对接家庭自动化或邮件网关

设置 `FALL_GUARD_WEBHOOK_URL` 后，后端以 JSON POST 发送事件 ID、房间、时间、分数、状态和复核链接。接收端必须使用 HTTPS、鉴权、幂等 event ID，并限制重试。邮件建议通过该 webhook 作为备用和每日健康摘要，不应作为唯一即时报警。

## 4. 故障与隐私流程

- 摄像头离线、画面冻结、推理停止、磁盘不足和通知失败是“系统故障”，不能伪装成“没有跌倒”。
- 摄像头桥负责采集进程重启；backend 负责帧时间、模型心跳、磁盘和通知投递状态；前端分别显示这些状态。
- Bark、ntfy、Telegram、webhook 中凡已配置的通道都会独立投递；失败按 `0/5/30` 秒进行最多三次有限重试，每次结果都写入事件数据库。不要只配置一个自己无法稳定接收的通道。
- 默认只留事件证据，不长期保存正常活动原始视频；证据到 `FALL_GUARD_RETENTION_DAYS` 后删除。
- 远程通知仅附复核链接；家属账号按最小权限授权。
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
docker compose --profile cloudflare --env-file .env logs --tail 200 cloudflared
docker compose --env-file .env exec backend python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
Invoke-WebRequest http://127.0.0.1:8080/healthz
Invoke-WebRequest http://127.0.0.1:25860/v1/health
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
