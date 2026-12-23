# Fall Guard 后端

本目录提供单机、单管理员、局域网优先的实时跌倒监测后端。它负责读取 USB/RTSP 摄像头、以因果时间窗运行 VideoMAE 推理、合并跌倒候选、保存可复核证据，并通过 Bark、ntfy、Telegram 或通用 Webhook 发送通知。它是教学与家庭实验系统，不是医疗器械，也不能代替人工确认或紧急呼叫服务。

## 运行方式

容器部署请使用项目根目录的 Compose 配置。后端镜像必须提供 CUDA 版 PyTorch 2.6 或更高版本；`requirements.txt` 故意不安装 CPU 版 PyTorch，以免覆盖镜像中的 CUDA 运行时。

直接运行核心 API（默认使用 mock 摄像头与 mock 推理）可执行：

```powershell
py -3.10 -m pip install -r repository\fall_guard_system\backend\requirements-core.txt
$env:PYTHONPATH = "repository\fall_guard_system\backend"
py -3.10 -m fall_guard_backend.main
```

服务默认监听 `0.0.0.0:8000`，健康检查为 `GET /health`。Windows 上的 USB 摄像头通常不能直接透传给 Linux Docker 容器；部署层应通过宿主机摄像头桥接服务输出 RTSP/HTTP 流，再把流地址配置给容器。Linux 主机可根据设备和驱动情况直接映射 `/dev/video*`。

## 关键配置

所有配置均可通过环境变量提供：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `FALL_GUARD_ENGINE` | `mock` | `mock`、`videomae` 或 `auto` |
| `FALL_GUARD_MODEL_PATH` | 空 | 本地 VideoMAE 模型目录；生产模式必须准备模型文件 |
| `FALL_GUARD_DATA_DIR` | `./data` | SQLite、截图、ROI 和录像的持久化目录 |
| `FALL_GUARD_CAMERAS_JSON` | 两路 mock | 摄像头数组，例如下方配置 |
| `FALL_GUARD_SAMPLE_FPS` | `8` | 每路采样帧率 |
| `FALL_GUARD_WINDOW_SECONDS` | `2` | 严格因果窗口长度 |
| `FALL_GUARD_NUM_FRAMES` | `16` | 每次模型输入帧数 |
| `FALL_GUARD_STRIDE_SECONDS` | `0.5` | 推理步长 |
| `FALL_GUARD_THRESHOLD` | `0.90` | 跌倒候选阈值 |
| `FALL_GUARD_CONFIRM_SECONDS` | `1.0` | 候选时间跨度达到该值才报警 |
| `FALL_GUARD_CANDIDATE_MERGE_GAP_SECONDS` | `1.0` | 相邻候选合并间隔 |
| `FALL_GUARD_EVENT_COOLDOWN_SECONDS` | `30` | 单摄像头报警冷却时间 |
| `FALL_GUARD_PRE_ROLL_SECONDS` | `15` | 证据录像报警前时长 |
| `FALL_GUARD_POST_ROLL_SECONDS` | `30` | 证据录像报警后时长 |
| `FALL_GUARD_RETENTION_DAYS` | `14` | 证据与事件自动保留天数 |
| `FALL_GUARD_ADMIN_PASSWORD` | 开发默认值 | 部署时必须修改 |
| `FALL_GUARD_SECRET_KEY` | 开发默认值 | Cookie 签名密钥，部署时必须修改 |
| `FALL_GUARD_CAMERA_BRIDGE_STATUS_PATH` | `DATA_DIR/host-camera-status.json` | Windows watcher 的只读公开状态文件；只影响设备状态展示，不参与构造流地址 |
| `FALL_GUARD_CAMERA_BRIDGE_STATUS_STALE_SECONDS` | `15` | watcher 心跳超过该秒数后标为过期 |
| `FALL_GUARD_PUBLIC_BASE_URL` | 空 | 通知中可远程打开的系统基址 |
| `FALL_GUARD_BARK_URL` | 空 | Bark Server 的 Docker 内网基址 |
| `FALL_GUARD_BARK_DEVICE_KEY` | 空 | 手机向该 Bark Server 注册后得到的设备键 |
| `FALL_GUARD_BARK_USERNAME` / `FALL_GUARD_BARK_PASSWORD` | 空 | Bark Server `/push` Basic Auth |
| `FALL_GUARD_BARK_LEVEL` | `timeSensitive` | `active`、`timeSensitive`、`passive` 或 `critical` |
| `FALL_GUARD_NTFY_URL` | 空 | ntfy topic URL |
| `FALL_GUARD_TELEGRAM_BOT_TOKEN` | 空 | Telegram Bot Token |
| `FALL_GUARD_TELEGRAM_CHAT_ID` | 空 | Telegram Chat ID |
| `FALL_GUARD_WEBHOOK_URL` | 空 | 通用 JSON Webhook URL |

摄像头 JSON 示例：

```json
[
  {"id":"cam1","name":"客厅","source":"rtsp://reader:password@mediamtx:8554/cam1","enabled":true},
  {"id":"cam2","name":"书房","source":"rtsp://reader:password@mediamtx:8554/cam2","enabled":true}
]
```

`source` 可为 OpenCV 设备序号、视频文件、RTSP/HTTP URL 或 `mock://...`。每个房间独立报警；系统不会以“全屋去重”压掉另一房间同一时刻发生的真实事件。

## 判定和证据

后端只使用当前与过去帧：8 FPS 下先形成完整 2 秒因果窗口，再均匀选择 16 帧，每 0.5 秒推理一次。分数不低于 0.90 记为候选；候选之间间隔不超过 1 秒即合并，首次到末次候选跨度达到 1 秒才产生报警。报警后同一摄像头冷却 30 秒。

每次报警保存全景截图、模型中心 ROI、候选分数序列以及报警前 15 秒至报警后 30 秒的 MP4。首选输出 H.264/yuv420p；若主机缺少 ffmpeg，后端会回退到 OpenCV `mp4v` 并在状态中暴露警告。过期清理只允许删除证据根目录下、且目录名与事件 ID 完全一致的目录。

## 主要接口

- `POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me`
- `GET /api/v1/status`、`GET /api/v1/cameras`
- `GET /api/v1/host-cameras`（USB 自动发现、稳定映射和 Windows FFmpeg 桥心跳）
- `POST /api/v1/cameras/{camera_id}/restart`
- `GET /api/v1/cameras/{camera_id}/snapshot`
- `GET /api/v1/cameras/{camera_id}/stream.mjpg`
- `GET /api/v1/events`、`GET /api/v1/events/{event_id}`
- `POST /api/v1/events/{event_id}/feedback`
- `POST /api/v1/events/{event_id}/resolve`
- `GET /api/v1/events/{event_id}/snapshot|roi|clip`
- `GET /api/v1/settings`、`PUT /api/v1/settings`
- `POST /api/v1/notifications/test`
- `GET /api/ws`（状态和报警实时推送）

除 `/health`、`/api/health` 和登录接口外，接口均受单管理员签名 Cookie 保护。远程访问应通过受 Cloudflare Access 保护的 frontend hostname，或通过经过授权的私人网络入口；不要为 backend 创建公开 hostname，也不要直接把 8000 端口暴露到公网。

通知通道相互独立，单个通道失败不会阻塞其他通道；默认在首次失败后约 5 秒、30 秒重试，并将每次尝试写入 SQLite。通知中的链接指向对应事件复核页，管理员可查看截图、ROI、录像和分数后标记为“确认跌倒”“可接受的快速动作”“误报”或“不确定”。

## 测试

```powershell
py -3.10 -m unittest discover -s repository\fall_guard_system\tests\backend -p "test_*.py" -v
py -3.10 -m compileall -q repository\fall_guard_system\backend
```

媒体编码测试要求环境中安装 OpenCV、ffmpeg 和 ffprobe。VideoMAE 的权重、标签映射、训练数据许可与实际家庭视角上的召回率必须单独核验；默认 mock 模式只能验证系统链路，不能证明模型效果。
