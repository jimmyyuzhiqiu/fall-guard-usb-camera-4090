# Security Policy

## Supported version

Security fixes are applied to the current default branch. This project is a
local educational prototype and does not make medical-device or availability
guarantees.

## Reporting a vulnerability

Use GitHub private vulnerability reporting when it is available for the
repository. Do not include passwords, RTSP URLs, camera identifiers, household
video, or event evidence in a public issue.

If private reporting is unavailable, open a public issue containing only a
minimal non-sensitive description and ask the maintainers for a private contact
channel.

## Deployment expectations

- Keep the web, RTSP, and ntfy ports on loopback unless a private authenticated
  access layer is configured.
- Protect the browser dashboard with a Cloudflare Access allowlist and an
  approved OTP/MFA identity provider. Keep the Fall Guard application login
  enabled as a separate control.
- Native ntfy clients cannot complete an interactive Access login. If ntfy is
  routed through a separate Tunnel hostname, require HTTPS, deny anonymous
  topic access, use independent strong user credentials, and grant the family
  reader and backend notifier only the permissions they need.
- Use independent random values for dashboard sessions and RTSP publishing and
  reading.
- Treat the host-written public bridge status as untrusted input.
- Keep `.env`, Tunnel credential JSON, real cloudflared configuration, model
  weights, runtime data, and bridge private state out of Git.
