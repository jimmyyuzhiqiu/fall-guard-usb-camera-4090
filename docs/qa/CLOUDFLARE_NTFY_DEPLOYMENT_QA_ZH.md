# Cloudflare Tunnel 与 ntfy 手机通知部署验收

日期：2026-07-26

## 当前结论

已为 Fall Guard 创建专用 Cloudflare Tunnel，仓库的 Docker Compose 使用独立 `cloudflare` profile 运行固定版本 `cloudflare/cloudflared:2026.7.3`。本机 ntfy 已迁移到 `http://127.0.0.1:25860`，`/v1/health` 实测返回 HTTP 200。

控制面已经为 dashboard 准备 Cloudflare Access 自托管应用和账户所有者 OTP 允许策略。专用 Tunnel、公网 DNS、Access 拦截、ntfy 匿名权限和后端真实测试投递已经通过。还需要用户在手机上完成 `family` 登录、订阅和锁屏推送复核；在这一步通过前，不能把“手机后台稳定收到报警”写成完成。

文档和仓库不记录 Access 允许邮箱、Tunnel 凭据、通知 token、Tunnel 标识符或 Access audience。

## 安全边界

| 入口 | 内部目标 | 认证要求 |
| --- | --- | --- |
| `https://guard.lingxiforge.com` | `frontend:8080` | Cloudflare Access OTP/允许名单，以及 Fall Guard 自身登录 |
| `https://notify.lingxiforge.com` | `ntfy-proxy:8080` → `ntfy:80` | HTTP 强制 301 到 HTTPS；ntfy 登录；匿名默认拒绝，`family` 只读，`notifier` 只写 |

dashboard 和 ntfy 不能使用同一套入口策略。浏览器 dashboard 必须有 Cloudflare Access；ntfy 原生手机 App 无法完成交互式 Access 登录，所以 notification hostname 不套该登录页，而是依靠 ntfy 自身认证和最小权限 ACL。RTSP、backend 8000 和本机管理端口均不得创建公开 hostname。

## 已确认项目

| 检查 | 结果 |
| --- | --- |
| 专用 Tunnel 资源 | 已创建，与已有其他 Tunnel 隔离 |
| Docker cloudflared | Compose profile 已定义，镜像固定为 `2026.7.3` |
| 凭据处理 | 真实 Tunnel 凭据和运行时配置位于 Git 忽略路径或仓库外 |
| ntfy 本机地址 | `http://127.0.0.1:25860` |
| ntfy 本机健康检查 | HTTP 200 |
| ntfy 容器内投递地址 | backend 保持使用 `http://ntfy` |
| ntfy ACL | `family` 只读、`notifier` 只写，匿名默认拒绝 |

## 公网端到端检查

| 检查 | 通过条件 | 当前状态 |
| --- | --- | --- |
| Tunnel 在线 | cloudflared 日志显示连接已注册，Cloudflare 控制面显示 healthy | 通过：4 条 QUIC 连接 |
| Dashboard DNS | `guard.lingxiforge.com` 代理到专用 Tunnel | 通过：proxied CNAME 已创建 |
| ntfy DNS | `notify.lingxiforge.com` 代理到专用 Tunnel | 通过：proxied CNAME 已创建 |
| Access 拦截 | 未登录访问 dashboard 跳转到 Cloudflare Access | 通过：HTTP 302 跳转 Access |
| Dashboard 登录 | 通过 OTP 后仍需 Fall Guard 管理员登录，随后页面和 API 正常 | 待用户完成 OTP 交互 |
| ntfy HTTPS 强制 | `http://notify.lingxiforge.com/...` 保留路径和查询参数跳转 HTTPS | 通过：HTTP 301 |
| ntfy 公网健康 | `https://notify.lingxiforge.com/v1/health` 返回 HTTP 200 | 通过：HTTP 200 |
| ntfy 匿名权限 | 匿名读取和发布 `fall-guard-alerts` 均返回 `401` 或 `403` | 通过：读取 403、发布 403 |
| ntfy 最小权限 | `family` 可以读取但不能发布，`notifier` 可以发布但不能读取 | ACL 配置通过；手机登录行为待复核 |
| 后端测试报警 | 网页“发送测试通知”返回成功，投递日志记录 ntfy HTTP 200 | 通过：首次投递 HTTP 200 |
| 手机后台推送 | 锁屏和 ntfy App 后台状态均能收到测试报警，按钮打开受认证事件页 | 待实测 |

## 启动和本机检查

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d
docker compose --profile cloudflare --env-file .env up -d cloudflared
docker compose --profile cloudflare --env-file .env ps
docker compose --profile cloudflare --env-file .env logs --tail 100 cloudflared
Invoke-WebRequest http://127.0.0.1:25860/v1/health
```

不要把日志中可能出现的凭据、hostname 以外的账户信息或完整请求头复制到公开 issue。若 Tunnel 不能连接，先检查 profile 是否启用、配置文件和凭据的只读挂载是否存在，再检查主机出站网络；不要通过路由器端口转发绕过 Tunnel。

## 手机 ntfy 设置

完成公网检查后，在 iPhone 或 Android 的 ntfy App 中：

1. 添加服务器 `https://notify.lingxiforge.com`。
2. 使用现有 `family` 账号登录，不要复用 Fall Guard 管理员密码。
3. 在该自定义服务器订阅 `fall-guard-alerts`。
4. 允许系统通知，并关闭会阻止 ntfy 后台运行的省电限制。
5. 从 Fall Guard “通知”页发送测试通知，分别在亮屏、锁屏和 App 退出前台时验证。

iPhone 即时推送依赖 `NTFY_UPSTREAM_BASE_URL=https://ntfy.sh`。上游只接收 poll request，事件正文仍从自托管服务器获取；若移除该上游依赖，iOS 后台通知可能明显延迟。

DNS 记录创建前，本机解析器曾查询过 `notify.lingxiforge.com`，因此短暂缓存了 NXDOMAIN；外部 Google DoH 已返回 Cloudflare A 记录，Cloudflare 边缘 HTTPS 和 Tunnel 路由也已通过。若手机刚配置时仍提示找不到服务器，等待负缓存过期或切换一次 Wi-Fi/蜂窝网络后重试，不要改用裸 IP。

## 限制

- Tunnel、Cloudflare、家庭网络或主机任一环节离线都会阻断远程复核或推送。
- ntfy health HTTP 200 只证明服务进程可达，不证明 ACL、后端投递或手机系统通知已经正常。
- 每次修改 DNS、Access、ntfy 用户/ACL、容器版本或移动端系统设置后，都应重复公网鉴权和锁屏推送测试。
- 本系统是本地教学与家庭实验，不是医疗器械，不能作为唯一求救通道。
