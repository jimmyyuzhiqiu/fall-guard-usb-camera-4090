# 本机 Docker 部署验收

- 初始验收：2026-07-22
- ntfy 本机端口复核：2026-07-26

## 当前结论

正式 `.env` 已创建，MediaMTX、VideoMAE/FastAPI 后端、React/Nginx 前端和 ntfy 均已通过 Docker Compose 启动。四个容器健康检查全部为 `healthy`，公开端口只绑定到 `127.0.0.1`。

Windows `FallGuard-CameraBridge` 计划任务已按当前普通用户权限安装并正在运行。摄像头桥每 3 秒持续刷新公开心跳；本机目前只发现三个虚拟摄像头，均被排除，因此 `cam1` 和 `cam2` 正常处于等待实体 USB 设备的状态。

## 实测结果

| 检查 | 结果 |
| --- | --- |
| Dashboard `http://127.0.0.1:8080` | 健康，登录验证通过 |
| MediaMTX `127.0.0.1:8554` | 健康，仅本机可访问 |
| ntfy `http://127.0.0.1:25860` | 健康，仅本机可访问，`/v1/health` 返回 HTTP 200 |
| backend | 健康，SQLite/WAL 正常 |
| Windows watcher | 计划任务运行中，连续心跳可前进 |
| USB 自动发现 API | `scanning`，两路 `waiting`，状态未过期 |
| 虚拟摄像头策略 | WebcastMate、ToDesk、OBS 均被忽略 |
| ntfy 权限 | `family` 只读，`notifier` 只写 |
| 后端测试通知 | 首次投递成功，HTTP 200，family 可读取消息 |

Windows 当前保留的 TCP 端口范围覆盖了原先的 `2586`，因此主机映射已迁移到 `25860`。容器内 backend 仍通过 `http://ntfy` 投递，不受主机端口变化影响。Cloudflare 公网入口和手机推送的独立验收进度见 [`CLOUDFLARE_NTFY_DEPLOYMENT_QA_ZH.md`](CLOUDFLARE_NTFY_DEPLOYMENT_QA_ZH.md)。

## 部署中发现并修复的问题

Windows PowerShell 5.1 会把传入 `System.IO.File.Replace` 字符串参数的普通 `$null` 转成空字符串，导致首次写入后无法继续原子更新摄像头状态。现已改用 PowerShell 的 `NullString.Value` 传递真正的空备份路径，并增加连续覆盖写入和临时文件清理回归测试。

## 尚需实体设备完成的验收

- 当前没有实体 UVC 摄像头，所以尚未产生 `cam1` / `cam2` RTSP 发布流。
- VideoMAE 在收到首帧后懒加载；RTX 4090、Docker NVIDIA runtime 和模型挂载已通过前检，但本次部署尚未用实体 USB 画面触发最终 CUDA 推理。
- 插入摄像头后应依次验证客厅首次绑定、书房首次绑定、分别拔出、交换顺序重插，以及模型和事件证据生成。
