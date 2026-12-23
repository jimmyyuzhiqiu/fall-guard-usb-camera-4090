# Bark 手机报警部署验收

下文使用示例域名记录当时的测试，部署时请替换为自己的域名。

- 部署日期：2026-07-28
- Bark Server：`ghcr.io/finb/bark-server:v2.3.5`
- 公网入口：`https://bark.example.com`
- 推送等级：`timeSensitive`

## 当前结论

Bark Server 已作为 iPhone 主报警通道加入 Docker Compose，数据保存在独立 `bark_data` volume。Cloudflare 已创建代理 CNAME，并通过现有专用 Tunnel 将 `bark.example.com` 转发到 Docker 内网 `bark:8080`。公网 `/ping` 实测返回 HTTP 200；Bark、backend 和 cloudflared 容器均健康。

Bark App 必须直接调用 `/ping` 和 `/register`，因此这个 hostname 不使用交互式 Cloudflare Access。真正的 `/push` 由 Bark Server Basic Auth 保护；后端只通过 Docker 内网调用，设备键放在 JSON body 而不是 URL 中，避免出现在代理访问日志。dashboard 仍由 `guard.example.com` 的 Cloudflare Access 与 Fall Guard 登录双层保护。

## 验收矩阵

| 项目 | 期望 | 当前结果 |
| --- | --- | --- |
| Docker 镜像 | 固定 Bark Server 版本 | 通过：`v2.3.5` |
| Bark 持久化 | 重启后保留手机注册 | 通过：独立 `bark_data` volume |
| 公网 DNS | proxied CNAME 指向专用 Tunnel | 通过 |
| 公网健康 | `GET /ping` 返回 HTTP 200/pong | 通过 |
| 匿名推送 | 无 Basic Auth 不能调用 `/push` | 通过：服务拒绝 |
| 后端密钥处理 | device key 不出现在请求 URL | 通过：单元测试覆盖 |
| 后端配置发现 | 手机注册后显示 `bark` 通道 | 通过：已安全读取 1 台注册设备并载入 backend |
| Bark Server 接收 | Fall Guard 通过 `/push` 单次投递成功 | 通过：HTTP 200，1 次成功、无重试 |
| Apple APNs 投递 | Bark 后台/锁屏即时出现 | 通过：用户确认手机实际收到测试通知 |
| 点击通知 | 打开受认证的事件复核页 | 待真实事件或带链接测试 |

## 手机绑定

1. 在 Bark 中打开服务器列表，点 `+`。
2. 添加 `https://bark.example.com`，不要填写 ntfy 的 `family` 用户或 Fall Guard 网页密码。
3. 确认 Bark 获得系统通知权限；iPhone 中允许“时间敏感通知”。
4. 手机注册后，把服务端生成的设备键写入未受版本控制的 `.env` 的 `FALL_GUARD_BARK_DEVICE_KEY`。
5. 重建 backend，在网页通知页只选择 `bark` 发送测试；锁屏、Bark 完全退到后台和不同网络三种状态各测一次。

设备键、完整 Bark 推送 URL、Basic Auth 密码和 APNs token 都属于秘密，不进入 Git、文档、聊天或截图。Bark 只传输报警标题、简短正文和受认证复核链接；现场截图和录像不随通知上传。

## 排错边界

- `/ping` 成功只证明域名和 Tunnel 可达，不证明 APNs 已送达。
- 后端 HTTP 2xx 只证明 Bark Server 接受请求；必须用锁屏实收完成端到端验收。
- Bark Server 直接连接 Apple APNs，不依赖 ntfy 的上游 poll request；若失败，优先检查容器到 `api.push.apple.com:443` 的解析和连接。
- 修改 `.env` 后必须重建 backend；只重启旧容器不会载入新的 Compose 环境。
