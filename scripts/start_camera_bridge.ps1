[CmdletBinding()]
param(
    [string]$EnvFile = (Join-Path (Split-Path $PSScriptRoot -Parent) ".env"),
    [switch]$ListDevices,
    [string]$ListOptionsFor,
    [switch]$ShowRawSelectors,
    [switch]$DryRun,
    [switch]$ResetBindings,
    [ValidateSet('cam1', 'cam2')][string]$RebindCamera
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Import-DotEnv {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        throw "找不到环境文件：$Path。请先复制 .env.example 为 .env。"
    }
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        if ([string]::IsNullOrWhiteSpace($line) -or $line.TrimStart().StartsWith("#")) {
            continue
        }
        if ($line -notmatch '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
            throw "无法解析 .env 行：$line"
        }
        $name = $Matches[1]
        $value = $Matches[2].Trim()
        if ($value.Length -ge 2) {
            $first = $value[0]
            $last = $value[$value.Length - 1]
            if (($first -eq [char]34 -and $last -eq [char]34) -or ($first -eq [char]39 -and $last -eq [char]39)) {
                $value = $value.Substring(1, $value.Length - 2)
            }
        }
        [Environment]::SetEnvironmentVariable($name, $value, "Process")
    }
}

function Test-TruthyEnvironmentValue {
    param([AllowNull()][AllowEmptyString()][string]$Value)

    if ([string]::IsNullOrWhiteSpace($Value)) { return $false }
    return @('1', 'true', 'yes', 'on') -contains $Value.Trim().ToLowerInvariant()
}

Import-DotEnv -Path $EnvFile
$bridge = Join-Path $PSScriptRoot "camera_bridge.ps1"

$arguments = @{
    FfmpegPath = $(if ($env:FALL_GUARD_FFMPEG_PATH) { $env:FALL_GUARD_FFMPEG_PATH } else { "ffmpeg" })
}
if ($ListDevices) { $arguments.ListDevices = $true }
if ($ListOptionsFor) { $arguments.ListOptionsFor = $ListOptionsFor }
if ($ShowRawSelectors) { $arguments.ShowRawSelectors = $true }
if ($DryRun) { $arguments.DryRun = $true }
if ($ResetBindings) { $arguments.ResetBindings = $true }
if ($RebindCamera) { $arguments.RebindCamera = $RebindCamera }
$arguments.AllowVirtual = Test-TruthyEnvironmentValue $env:FALL_GUARD_CAMERA_ALLOW_VIRTUAL
if ($env:FALL_GUARD_CAMERA_BRIDGE_STATE_ROOT) { $arguments.StateRoot = $env:FALL_GUARD_CAMERA_BRIDGE_STATE_ROOT }

if (-not $ListDevices -and -not $ListOptionsFor -and -not $ResetBindings -and -not $RebindCamera) {
    $arguments.Camera1Device = $env:FALL_GUARD_CAMERA1_DEVICE
    $arguments.Camera2Device = $env:FALL_GUARD_CAMERA2_DEVICE
    $arguments.RtspBaseUrl = $(if ($env:FALL_GUARD_RTSP_BASE_URL) { $env:FALL_GUARD_RTSP_BASE_URL } else { "rtsp://127.0.0.1:8554" })
    $arguments.RtspUsername = $env:RTSP_PUBLISH_USER
    $arguments.RtspPassword = $env:RTSP_PUBLISH_PASSWORD
    if ($env:FALL_GUARD_CAMERA_WIDTH) { $arguments.Width = [int]$env:FALL_GUARD_CAMERA_WIDTH }
    if ($env:FALL_GUARD_CAMERA_HEIGHT) { $arguments.Height = [int]$env:FALL_GUARD_CAMERA_HEIGHT }
    if ($env:FALL_GUARD_CAMERA_FPS) { $arguments.Framerate = [int]$env:FALL_GUARD_CAMERA_FPS }
    if ($env:FALL_GUARD_CAMERA_CODEC) { $arguments.VideoCodec = $env:FALL_GUARD_CAMERA_CODEC }
    if ($env:FALL_GUARD_CAMERA_BITRATE) { $arguments.VideoBitrate = $env:FALL_GUARD_CAMERA_BITRATE }
    if ($env:FALL_GUARD_CAMERA_RESTART_DELAY) { $arguments.RestartDelaySeconds = [int]$env:FALL_GUARD_CAMERA_RESTART_DELAY }
    if ($env:FALL_GUARD_CAMERA_SCAN_INTERVAL) { $arguments.ScanIntervalSeconds = [int]$env:FALL_GUARD_CAMERA_SCAN_INTERVAL }
    if ($env:FALL_GUARD_CAMERA_STALL_SECONDS) { $arguments.StallSeconds = [int]$env:FALL_GUARD_CAMERA_STALL_SECONDS }
}

& $bridge @arguments
exit $LASTEXITCODE
