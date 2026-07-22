# Fall Guard USB Camera for RTX 4090

A local-first, two-camera fall-alert research system for a living room and a
study. Windows owns the USB cameras through DirectShow and FFmpeg; Docker
Desktop runs MediaMTX, a FastAPI/VideoMAE backend, an Nginx/React review
console, and self-hosted ntfy.

> This is an educational and household experiment. It is not a medical device,
> cannot guarantee fall detection, and must not replace human confirmation or
> emergency services.

## Highlights

- Automatically discovers physical USB cameras while excluding common virtual
  cameras such as OBS, ToDesk, WebcastMate, and NextHuman.
- Persists living-room/study bindings so reconnect order does not swap rooms.
- Restarts only the failed FFmpeg stream after an exit or stalled progress.
- Runs causal VideoMAE inference on an NVIDIA GPU and stores reviewable event
  evidence locally.
- Keeps the dashboard, RTSP endpoint, and ntfy bound to loopback by default.
- Exposes explicit offline/error states instead of substituting stale or demo
  frames for a failed real camera.

## Requirements

- Windows 11 with Docker Desktop using the WSL2 backend
- NVIDIA RTX GPU and working Docker GPU support
- Windows FFmpeg with DirectShow and an H.264 encoder
- One or two UVC USB cameras
- A compatible VideoMAE checkpoint supplied separately

## Quick start

```powershell
Copy-Item .env.example .env
notepad .env
docker compose --env-file .env up -d --build
.\scripts\start_camera_bridge.ps1 -DryRun
.\scripts\install_camera_bridge_task.ps1
```

For the first automatic pairing, insert only the living-room camera, wait for
`cam1` to bind, and then insert the study camera for `cam2`. See the complete
[Chinese deployment guide](README_ZH.md) and
[USB discovery QA report](docs/qa/USB_AUTO_DISCOVERY_QA_ZH.md).

## Repository boundaries

The public repository intentionally excludes:

- `.env` and all credentials
- model weights and training outputs
- runtime databases, alerts, recordings, and camera hardware identifiers
- dataset-derived QA videos and frames whose redistribution terms are not part
  of this project

The source code is licensed under the [MIT License](LICENSE). Model weights,
datasets, base images, and third-party dependencies retain their own licenses;
details and tested revisions are recorded in [THIRD_PARTY.md](THIRD_PARTY.md).
The locally tested checkpoint is documented as CC BY-NC 4.0 and is not included
in this repository.

## Security

Do not expose ports 8080, 2586, or 8554 directly to the public Internet. Use a
private authenticated tunnel such as Tailscale Serve for remote review. Never
commit `.env`, event media, model weights, or the private camera-bridge state.
See [SECURITY.md](SECURITY.md) for reporting guidance.
