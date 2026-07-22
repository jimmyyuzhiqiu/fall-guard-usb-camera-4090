# USB 摄像头自动发现与热插拔验收

日期：2026-07-22

## 结论

Windows 摄像头桥、Docker 后端和“摄像机”管理页已经连成完整链路。安装一次当前用户计划任务后，watcher 会在登录时自动启动；实体 USB 摄像头插入后自动识别、绑定房间并推送到 `cam1` / `cam2`，拔出或采集异常后会等待并自动恢复。

本机当前只枚举到 WebcastMate、ToDesk 和 OBS 三个虚拟摄像头，三者均被默认策略正确排除。因此本轮已经完成真实 Windows 枚举、后台 watcher、状态文件、后端读取、Docker 和浏览器 UI 验收，但“实体 UVC 插入、画面出现、拔出、原设备重插”仍需在接入真实摄像头后完成最后一次现场验收。

## 已实现行为

- 默认只接受 DirectShow 枚举出的实体 USB PnP 视频设备；OBS、ToDesk、WebcastMate、NextHuman 等虚拟源不会占用房间。
- 首次空绑定时按顺序配对：先插客厅形成 `cam1` 绑定，再插书房形成 `cam2` 绑定。
- 同型号、同友好名设备使用 DirectShow alternative selector 区分；持久绑定后，日常拔插顺序不会交换房间。
- 已绑定设备暂时缺席时，陌生设备不会顶替，避免客厅和书房串换。
- 每 3 秒扫描一次热插拔。FFmpeg 退出或 20 秒没有视频进度时，只重启受影响的一路，指数退避上限为 30 秒。
- 公开状态只包含 SHA-256 设备代号、显示名和运行状态，不包含原始 PnP selector、RTSP URL、密码、PID 或 stderr。
- 后端只读公开状态；过期或无效状态会失败关闭。实时流断开后会清除缓存帧、时序窗口和旧分数，不会用旧画面伪装在线。
- 前端独立显示自动发现、房间映射、忽略设备和桥接故障；真实 API/媒体失败时不会退回演示画面。

## 自动化与集成结果

| 检查 | 结果 |
| --- | --- |
| PowerShell 5.1 解析、策略、配对、脱敏与计划任务测试 | 31/31 通过 |
| Python 后端单元测试 | 33/33 通过：Windows 环境通过 32 项业务/API 测试；生产容器通过 FFmpeg/OpenCV 媒体编码测试 |
| Python `compileall` | 通过 |
| React/Vitest | 13/13 通过 |
| TypeScript + Vite 生产构建 | 通过 |
| Docker Compose 配置校验 | 通过 |
| 后端 CUDA 镜像与前端 Nginx 镜像构建 | 通过 |
| 正式 launcher `-DryRun` 与计划任务安装 `-WhatIf` | 通过，未修改系统任务 |
| 桌面浏览器 1536×1024 | 摄像头状态、映射和单路重连交互通过；无控制台错误、无横向溢出 |
| 手机浏览器 390×844 | 摄像机导航和状态可见；无控制台错误、无横向溢出 |

## 本机真实枚举结果

短时启动后台 watcher 后，公开状态为 `scanning`、`auto_discovery=true`，两路均为 `waiting`：

| 设备 | 判定 | 是否可自动绑定 |
| --- | --- | --- |
| WebcastMate VirtualCamera | virtual | 否 |
| ToDesk Camera | virtual | 否 |
| OBS Virtual Camera | virtual | 否 |

后端 `HostCameraStatusReader` 成功读取同一份状态，并只返回允许的字段。公开 JSON 大小为 2,963 字节，低于 64 KiB 上限。

## 插入实体摄像头后的最终验收

首次配对不要同时插入两只尚未绑定的同型号摄像头：

1. 启动 Docker 服务并安装 watcher 计划任务。
2. 只插客厅摄像头，最多等待约 30 秒；确认网页显示 `cam1 / 客厅` 已绑定且有实时画面。
3. 再插书房摄像头；确认网页显示 `cam2 / 书房` 已绑定且有实时画面。
4. 分别拔出两只设备，确认只影响对应一路，页面不会继续展示旧帧。
5. 交换重插顺序，确认两路恢复原房间而不互换。
6. 重启 Windows 并登录，确认计划任务、Docker Desktop 和两路画面自动恢复。

如果默认 `1280x720@15` 不被设备支持，先运行：

```powershell
.\scripts\camera_bridge.ps1 -ListDevices
.\scripts\camera_bridge.ps1 -ListOptionsFor "摄像头完整名称"
```

然后按枚举结果修改 `.env` 中对应的宽、高、帧率或像素格式。
