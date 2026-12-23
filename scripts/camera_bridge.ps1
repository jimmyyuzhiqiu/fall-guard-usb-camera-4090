[CmdletBinding()]
param(
    [switch]$ListDevices,
    [string]$ListOptionsFor,
    [switch]$ShowRawSelectors,
    [switch]$DryRun,
    [switch]$ResetBindings,
    [ValidateSet('cam1', 'cam2')][string]$RebindCamera,
    [string]$Camera1Device = $env:FALL_GUARD_CAMERA1_DEVICE,
    [string]$Camera2Device = $env:FALL_GUARD_CAMERA2_DEVICE,
    [string]$RtspBaseUrl = $(if ($env:FALL_GUARD_RTSP_BASE_URL) { $env:FALL_GUARD_RTSP_BASE_URL } else { 'rtsp://127.0.0.1:8554' }),
    [string]$RtspUsername = $(if ($env:RTSP_PUBLISH_USER) { $env:RTSP_PUBLISH_USER } else { $env:FALL_GUARD_RTSP_PUBLISH_USER }),
    [string]$RtspPassword = $(if ($env:RTSP_PUBLISH_PASSWORD) { $env:RTSP_PUBLISH_PASSWORD } else { $env:FALL_GUARD_RTSP_PUBLISH_PASSWORD }),
    [int]$Width = $(if ($env:FALL_GUARD_CAMERA_WIDTH) { [int]$env:FALL_GUARD_CAMERA_WIDTH } else { 1280 }),
    [int]$Height = $(if ($env:FALL_GUARD_CAMERA_HEIGHT) { [int]$env:FALL_GUARD_CAMERA_HEIGHT } else { 720 }),
    [int]$Framerate = $(if ($env:FALL_GUARD_CAMERA_FPS) { [int]$env:FALL_GUARD_CAMERA_FPS } else { 15 }),
    [ValidateSet('auto', 'fixed')][string]$InputFormat = $(if ($env:FALL_GUARD_CAMERA_INPUT_FORMAT) { $env:FALL_GUARD_CAMERA_INPUT_FORMAT } else { 'auto' }),
    [string]$Camera1InputCodec = $env:FALL_GUARD_CAMERA1_INPUT_CODEC,
    [string]$Camera1PixelFormat = $env:FALL_GUARD_CAMERA1_PIXEL_FORMAT,
    [int]$Camera1InputWidth = $(if ($env:FALL_GUARD_CAMERA1_INPUT_WIDTH) { [int]$env:FALL_GUARD_CAMERA1_INPUT_WIDTH } else { 0 }),
    [int]$Camera1InputHeight = $(if ($env:FALL_GUARD_CAMERA1_INPUT_HEIGHT) { [int]$env:FALL_GUARD_CAMERA1_INPUT_HEIGHT } else { 0 }),
    [int]$Camera1InputFps = $(if ($env:FALL_GUARD_CAMERA1_INPUT_FPS) { [int]$env:FALL_GUARD_CAMERA1_INPUT_FPS } else { 0 }),
    [string]$Camera2InputCodec = $env:FALL_GUARD_CAMERA2_INPUT_CODEC,
    [string]$Camera2PixelFormat = $env:FALL_GUARD_CAMERA2_PIXEL_FORMAT,
    [int]$Camera2InputWidth = $(if ($env:FALL_GUARD_CAMERA2_INPUT_WIDTH) { [int]$env:FALL_GUARD_CAMERA2_INPUT_WIDTH } else { 0 }),
    [int]$Camera2InputHeight = $(if ($env:FALL_GUARD_CAMERA2_INPUT_HEIGHT) { [int]$env:FALL_GUARD_CAMERA2_INPUT_HEIGHT } else { 0 }),
    [int]$Camera2InputFps = $(if ($env:FALL_GUARD_CAMERA2_INPUT_FPS) { [int]$env:FALL_GUARD_CAMERA2_INPUT_FPS } else { 0 }),
    [string]$VideoCodec = $(if ($env:FALL_GUARD_CAMERA_CODEC) { $env:FALL_GUARD_CAMERA_CODEC } else { 'h264_nvenc' }),
    [string]$VideoBitrate = $(if ($env:FALL_GUARD_CAMERA_BITRATE) { $env:FALL_GUARD_CAMERA_BITRATE } else { '2500k' }),
    [int]$RestartDelaySeconds = $(if ($env:FALL_GUARD_CAMERA_RESTART_DELAY) { [int]$env:FALL_GUARD_CAMERA_RESTART_DELAY } else { 3 }),
    [int]$ScanIntervalSeconds = $(if ($env:FALL_GUARD_CAMERA_SCAN_INTERVAL) { [int]$env:FALL_GUARD_CAMERA_SCAN_INTERVAL } else { 3 }),
    [int]$StallSeconds = $(if ($env:FALL_GUARD_CAMERA_STALL_SECONDS) { [int]$env:FALL_GUARD_CAMERA_STALL_SECONDS } else { 20 }),
    [bool]$AllowVirtual = $false,
    [string]$StateRoot = $env:FALL_GUARD_CAMERA_BRIDGE_STATE_ROOT,
    [string]$FfmpegPath = $(if ($env:FALL_GUARD_FFMPEG_PATH) { $env:FALL_GUARD_FFMPEG_PATH } else { 'ffmpeg' })
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($StateRoot)) {
    $StateRoot = Join-Path (Split-Path $PSScriptRoot -Parent) 'runtime-camera-bridge'
}
. (Join-Path $PSScriptRoot 'camera_bridge_common.ps1')

if ($ScanIntervalSeconds -lt 2 -or $ScanIntervalSeconds -gt 60) {
    throw 'ScanIntervalSeconds 必须在 2 到 60 秒之间。'
}
if ($StallSeconds -lt 10 -or $StallSeconds -gt 300) {
    throw 'StallSeconds 必须在 10 到 300 秒之间。'
}
if ($RestartDelaySeconds -lt 1 -or $RestartDelaySeconds -gt 30) {
    throw 'RestartDelaySeconds 必须在 1 到 30 秒之间。'
}

function Add-BridgeRtspCredentials {
    param(
        [Parameter(Mandatory = $true)][string]$BaseUrl,
        [string]$Username,
        [string]$Password
    )

    if ([string]::IsNullOrWhiteSpace($Username)) {
        return $BaseUrl.TrimEnd('/')
    }
    if ([string]::IsNullOrWhiteSpace($Password)) {
        throw '设置 RTSP 用户名时也必须设置 RTSP 密码。'
    }
    $builder = New-Object System.UriBuilder($BaseUrl)
    $builder.UserName = $Username
    $builder.Password = $Password
    return $builder.Uri.AbsoluteUri.TrimEnd('/')
}

function Hide-BridgeRtspPassword {
    param([Parameter(Mandatory = $true)][string]$Url)

    $builder = New-Object System.UriBuilder($Url)
    if (-not [string]::IsNullOrEmpty($builder.Password)) {
        $builder.Password = '***'
    }
    return $builder.Uri.AbsoluteUri.TrimEnd('/')
}

function Get-BridgeDeviceKind {
    param($Device)

    if ($null -eq $Device) { return 'unknown' }
    if ($Device.IsPhysicalUsb) { return 'physical' }
    if ($Device.Selector.ToLowerInvariant().StartsWith('@device_sw_')) { return 'virtual' }
    return 'unknown'
}

function Get-BridgeDeviceRejectionReason {
    param(
        $Device,
        [bool]$IsEligible
    )

    if ($IsEligible) { return '' }
    if ($Device.IsNameExcluded) { return 'virtual_name_excluded' }
    if (-not $Device.IsPhysicalUsb) { return 'not_physical_usb' }
    return 'not_eligible'
}

function ConvertTo-BridgePublicSlotMode {
    param([AllowNull()][AllowEmptyString()][string]$BindingMode)

    if ($BindingMode -eq 'configured_hint') { return 'explicit' }
    return 'auto'
}

function ConvertTo-BridgePublicSlotStatus {
    param([AllowNull()][AllowEmptyString()][string]$InternalStatus)

    switch ($InternalStatus) {
        'online' { return 'streaming' }
        'starting' { return 'starting' }
        'ready' { return 'starting' }
        'initializing' { return 'starting' }
        'maintenance_restart' { return 'starting' }
        'waiting_for_bound_device' { return 'waiting' }
        'waiting_for_usb' { return 'waiting' }
        'pairing_required' { return 'waiting' }
        'pairing_blocked_by_missing_camera' { return 'waiting' }
        'configured_device_not_found' { return 'waiting' }
        default { return 'error' }
    }
}

function Format-BridgePublicTimestamp {
    param([Parameter(Mandatory = $true)][datetime]$Value)

    return $Value.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", [Globalization.CultureInfo]::InvariantCulture)
}

function New-BridgeCameraArguments {
    param(
        [Parameter(Mandatory = $true)][ValidateSet('cam1', 'cam2')][string]$SlotId,
        [Parameter(Mandatory = $true)][string]$DeviceSelector,
        [Parameter(Mandatory = $true)][string]$TargetUrl
    )

    $inputCodec = if ($SlotId -eq 'cam1') { $Camera1InputCodec } else { $Camera2InputCodec }
    $pixelFormat = if ($SlotId -eq 'cam1') { $Camera1PixelFormat } else { $Camera2PixelFormat }
    $inputWidth = if ($SlotId -eq 'cam1') { $Camera1InputWidth } else { $Camera2InputWidth }
    $inputHeight = if ($SlotId -eq 'cam1') { $Camera1InputHeight } else { $Camera2InputHeight }
    $inputFps = if ($SlotId -eq 'cam1') { $Camera1InputFps } else { $Camera2InputFps }
    $hasSlotProfile = $inputWidth -gt 0 -and $inputHeight -gt 0 -and $inputFps -gt 0
    if (($inputWidth -gt 0 -or $inputHeight -gt 0 -or $inputFps -gt 0) -and -not $hasSlotProfile) {
        throw "$SlotId 输入档位必须同时设置 width、height 和 fps。"
    }
    if (-not $hasSlotProfile) {
        $inputWidth = $Width
        $inputHeight = $Height
        $inputFps = $Framerate
    }
    $gop = [Math]::Max(1, $Framerate * 2)
    $arguments = @(
        '-hide_banner',
        '-nostdin',
        '-nostats',
        '-loglevel', 'error',
        '-progress', 'pipe:1',
        '-stats_period', '2',
        '-thread_queue_size', '512',
        '-rtbufsize', '512M',
        '-use_wallclock_as_timestamps', '1'
    )
    if (-not [string]::IsNullOrWhiteSpace($inputCodec)) {
        $arguments += @('-vcodec', $inputCodec)
    }
    if (-not [string]::IsNullOrWhiteSpace($pixelFormat)) {
        $arguments += @('-pixel_format', $pixelFormat)
    }
    if ($InputFormat -eq 'fixed' -or $hasSlotProfile) {
        $arguments += @(
            '-framerate', $inputFps.ToString(),
            '-video_size', "${inputWidth}x${inputHeight}"
        )
    }
    $arguments += @(
        '-f', 'dshow',
        '-i', "video=$DeviceSelector",
        '-an',
        '-vf', "fps=$Framerate,format=yuv420p",
        '-c:v', $VideoCodec
    )
    if ($VideoCodec -eq 'h264_nvenc') {
        $arguments += @('-preset', 'p4', '-tune', 'll', '-rc', 'cbr', '-zerolatency', '1')
    }
    elseif ($VideoCodec -eq 'libx264') {
        $arguments += @('-preset', 'veryfast', '-tune', 'zerolatency')
    }
    $arguments += @(
        '-b:v', $VideoBitrate,
        '-maxrate', $VideoBitrate,
        '-bufsize', $VideoBitrate,
        '-g', $gop.ToString(),
        '-keyint_min', $gop.ToString(),
        '-f', 'rtsp',
        '-rtsp_transport', 'tcp',
        $TargetUrl
    )
    return $arguments
}

function Get-BridgeBindingFileStamp {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) { return 'missing' }
    $item = Get-Item -LiteralPath $Path
    return '{0}:{1}' -f $item.LastWriteTimeUtc.Ticks, $item.Length
}

function Get-BridgePresentCameraStamp {
    try {
        $ids = @(
            Get-PnpDevice -PresentOnly -Class Camera -ErrorAction Stop |
                ForEach-Object { [string]$_.InstanceId } |
                Where-Object { -not [string]::IsNullOrWhiteSpace($_) } |
                Sort-Object
        )
        return ($ids -join "`n")
    }
    catch {
        # DirectShow process liveness remains the fallback when the PnP cmdlet
        # is unavailable. An empty stable stamp deliberately avoids probing a
        # camera that is already being captured.
        return ''
    }
}

function Test-BridgeAllSlotsActive {
    param([Parameter(Mandatory = $true)][hashtable]$States)

    foreach ($state in $States.Values) {
        if ($null -eq $state.Process) { return $false }
        try {
            if ($state.Process.HasExited) { return $false }
        }
        catch {
            return $false
        }
    }
    return $true
}

function Get-BridgeErrorTail {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    try {
        return ((Get-Content -LiteralPath $Path -Tail 12 -ErrorAction Stop) -join ' | ')
    }
    catch {
        return ''
    }
}

function Stop-BridgeCameraProcess {
    param(
        [Parameter(Mandatory = $true)]$State,
        [Parameter(Mandatory = $true)][string]$Reason
    )

    if ($null -ne $State.Process) {
        try {
            if (-not $State.Process.HasExited) { $State.Process.Kill() }
            [void]$State.Process.WaitForExit(3000)
        }
        catch {}
        finally {
            try { $State.Process.Dispose() } catch {}
            $State.Process = $null
        }
    }
    $errorTail = Get-BridgeErrorTail $State.ErrorPath
    if (-not [string]::IsNullOrWhiteSpace($errorTail)) {
        Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'warning' -Message ("$($State.SlotId) $Reason; ffmpeg: $errorTail")
    }
    Remove-Item -LiteralPath $State.ProgressPath -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $State.ErrorPath -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $State.ProcessMarkerPath -Force -ErrorAction SilentlyContinue
}

function Clear-StaleBridgeProcesses {
    param([Parameter(Mandatory = $true)][string]$PrivateWorkPath)

    $expectedName = [IO.Path]::GetFileNameWithoutExtension($script:ResolvedFfmpeg)
    foreach ($slotId in @('cam1', 'cam2')) {
        $markerPath = Join-Path $PrivateWorkPath "$slotId.process.json"
        if (-not (Test-Path -LiteralPath $markerPath)) { continue }
        try {
            $marker = Get-Content -LiteralPath $markerPath -Raw -Encoding UTF8 | ConvertFrom-Json
            $process = Get-Process -Id ([int]$marker.process_id) -ErrorAction SilentlyContinue
            if ($null -ne $process -and $process.ProcessName.Equals($expectedName, [StringComparison]::OrdinalIgnoreCase)) {
                $expectedStart = [DateTimeOffset]::Parse([string]$marker.started_at).UtcDateTime
                $actualStart = $process.StartTime.ToUniversalTime()
                if ([Math]::Abs(($actualStart - $expectedStart).TotalSeconds) -lt 10) {
                    $process.Kill()
                    [void]$process.WaitForExit(3000)
                    Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'warning' -Message "$slotId 已清理上次监督器异常退出后遗留的 FFmpeg。"
                }
            }
        }
        catch {
            Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'warning' -Message "$slotId 遗留进程标记无法验证，已忽略。"
        }
        finally {
            Remove-Item -LiteralPath $markerPath -Force -ErrorAction SilentlyContinue
        }
    }
}

function Set-BridgeBackoff {
    param(
        [Parameter(Mandatory = $true)]$State,
        [Parameter(Mandatory = $true)][string]$ReasonCode,
        [Parameter(Mandatory = $true)][string]$Message
    )

    $now = (Get-Date).ToUniversalTime()
    $State.Status = 'backoff'
    $State.ReasonCode = $ReasonCode
    $State.Message = $Message
    $State.NextStartAt = $now.AddSeconds($State.BackoffSeconds)
    $State.RestartCount++
    $State.BackoffSeconds = [Math]::Min(30, [Math]::Max($RestartDelaySeconds, $State.BackoffSeconds * 2))
}

function Start-BridgeCameraProcess {
    param(
        [Parameter(Mandatory = $true)]$State,
        [Parameter(Mandatory = $true)]$Resolution,
        [Parameter(Mandatory = $true)][string]$TargetUrl
    )

    Remove-Item -LiteralPath $State.ProgressPath -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $State.ErrorPath -Force -ErrorAction SilentlyContinue
    $arguments = New-BridgeCameraArguments -SlotId $State.SlotId -DeviceSelector $Resolution.Device.Selector -TargetUrl $TargetUrl
    $argumentLine = (@($arguments | ForEach-Object { ConvertTo-BridgeNativeArgument $_ }) -join ' ')
    $safeTarget = Hide-BridgeRtspPassword $TargetUrl
    Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'info' -Message ("启动 $($State.SlotId) '$($Resolution.Device.FriendlyName)' device=sha256:$($Resolution.Device.PublicId) -> $safeTarget")
    try {
        $State.Process = Start-Process -FilePath $script:ResolvedFfmpeg -ArgumentList $argumentLine -NoNewWindow -PassThru -RedirectStandardOutput $State.ProgressPath -RedirectStandardError $State.ErrorPath
        $State.DeviceSelector = $Resolution.Device.Selector
        $State.DeviceId = $Resolution.Device.PublicId
        $State.DeviceName = $Resolution.Device.FriendlyName
        $State.DeviceKind = Get-BridgeDeviceKind $Resolution.Device
        $State.StartedAt = (Get-Date).ToUniversalTime()
        $State.LastProgressAt = $null
        $State.LastProgressStamp = $null
        $State.Status = 'starting'
        $State.ReasonCode = 'ffmpeg_starting'
        $State.Message = '摄像头已识别，正在建立实时流。'
        $marker = [ordered]@{
            schema_version = 1
            slot_id = $State.SlotId
            process_id = $State.Process.Id
            started_at = $State.Process.StartTime.ToUniversalTime().ToString('o')
        }
        Write-BridgeAtomicUtf8 -Path $State.ProcessMarkerPath -Content ($marker | ConvertTo-Json -Depth 4)
    }
    catch {
        if ($null -ne $State.Process) { Stop-BridgeCameraProcess -State $State -Reason 'start_failed' }
        Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'error' -Message ("$($State.SlotId) FFmpeg 启动失败：$($_.Exception.Message)")
        Set-BridgeBackoff -State $State -ReasonCode 'ffmpeg_start_failed' -Message 'FFmpeg 启动失败，将自动重试。'
    }
}

function Sync-BridgeCameraState {
    param(
        [Parameter(Mandatory = $true)]$State,
        [Parameter(Mandatory = $true)]$Resolution,
        [Parameter(Mandatory = $true)][string]$TargetUrl
    )

    $now = (Get-Date).ToUniversalTime()
    if ($Resolution.Status -ne 'resolved' -or $null -eq $Resolution.Device) {
        if ($null -ne $State.Process) {
            Stop-BridgeCameraProcess -State $State -Reason $Resolution.Status
        }
        $State.DeviceSelector = $null
        if ($null -ne $Resolution.Binding) {
            $State.DeviceId = [string]$Resolution.Binding.publicDeviceId
            $State.DeviceName = [string]$Resolution.Binding.friendlyName
            $State.BindingMode = [string]$Resolution.Binding.bindingMode
        }
        else {
            $State.DeviceId = ''
            $State.DeviceName = ''
            $State.BindingMode = 'auto'
        }
        $State.DeviceKind = 'unknown'
        $State.Status = $Resolution.Status
        $State.ReasonCode = $Resolution.Status
        $State.Message = $Resolution.Reason
        $State.NextStartAt = $now
        $State.BackoffSeconds = $RestartDelaySeconds
        return
    }

    $State.LastSeenAt = $now
    $State.DeviceId = $Resolution.Device.PublicId
    $State.DeviceName = $Resolution.Device.FriendlyName
    $State.DeviceKind = Get-BridgeDeviceKind $Resolution.Device
    $State.BindingMode = [string]$Resolution.Binding.bindingMode
    if ($null -ne $State.Process -and -not $State.DeviceSelector.Equals($Resolution.Device.Selector, [System.StringComparison]::OrdinalIgnoreCase)) {
        Stop-BridgeCameraProcess -State $State -Reason 'device_binding_changed'
        $State.NextStartAt = $now
        $State.BackoffSeconds = $RestartDelaySeconds
    }

    if ($null -ne $State.Process) {
        if ($State.Process.HasExited) {
            $exitCode = $State.Process.ExitCode
            Stop-BridgeCameraProcess -State $State -Reason "exit=$exitCode"
            Set-BridgeBackoff -State $State -ReasonCode 'ffmpeg_exited' -Message ("FFmpeg 已退出（代码 $exitCode），将自动重试。")
            return
        }

        if (Test-Path -LiteralPath $State.ProgressPath) {
            $progressItem = Get-Item -LiteralPath $State.ProgressPath
            if ($progressItem.Length -gt 67108864) {
                Stop-BridgeCameraProcess -State $State -Reason 'progress_file_rotation'
                $State.Status = 'maintenance_restart'
                $State.ReasonCode = 'progress_file_rotation'
                $State.Message = '健康进度文件已到轮换上限，正在单路平滑重启。'
                $State.NextStartAt = $now
                $State.BackoffSeconds = $RestartDelaySeconds
                return
            }
            $stamp = $progressItem.LastWriteTimeUtc
            if ($null -eq $State.LastProgressStamp -or $stamp -gt $State.LastProgressStamp) {
                $State.LastProgressStamp = $stamp
                $State.LastProgressAt = $now
                $State.Status = 'online'
                $State.ReasonCode = ''
                $State.Message = ''
                if (($now - $State.StartedAt).TotalSeconds -ge 30) {
                    $State.BackoffSeconds = $RestartDelaySeconds
                }
            }
        }
        $progressReference = if ($null -ne $State.LastProgressAt) { $State.LastProgressAt } else { $State.StartedAt }
        if (($now - $progressReference).TotalSeconds -gt $StallSeconds) {
            Stop-BridgeCameraProcess -State $State -Reason 'progress_stalled'
            Set-BridgeBackoff -State $State -ReasonCode 'stream_stalled' -Message '超过健康时限没有新帧，已重启该路。'
        }
        return
    }

    if ($now -ge $State.NextStartAt) {
        Start-BridgeCameraProcess -State $State -Resolution $Resolution -TargetUrl $TargetUrl
    }
}

function New-BridgePublicStatus {
    param(
        [Parameter(Mandatory = $true)][string]$SupervisorStatus,
        [Parameter(Mandatory = $true)][string]$Enumerator,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][object[]]$AllDevices,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][object[]]$EligibleDevices,
        [Parameter(Mandatory = $true)][object[]]$Resolutions,
        [Parameter(Mandatory = $true)][hashtable]$States
    )

    $eligibleMap = @{}
    foreach ($device in $EligibleDevices) { $eligibleMap[$device.Selector.ToLowerInvariant()] = $true }
    $assigned = @{}
    foreach ($resolution in $Resolutions) {
        if ($null -ne $resolution.Device) {
            $assigned[$resolution.Device.Selector.ToLowerInvariant()] = $resolution.Spec.Id
        }
    }
    $publicDevices = @()
    foreach ($device in $AllDevices) {
        $key = $device.Selector.ToLowerInvariant()
        $isEligible = $eligibleMap.ContainsKey($key)
        $assignedSlot = $null
        if ($assigned.ContainsKey($key)) { $assignedSlot = $assigned[$key] }
        $publicDevices += [ordered]@{
            id = "sha256:$($device.PublicId)"
            name = $device.FriendlyName
            kind = Get-BridgeDeviceKind $device
            eligible = [bool]$isEligible
            reason = Get-BridgeDeviceRejectionReason -Device $device -IsEligible $isEligible
            assigned_slot = $assignedSlot
        }
    }

    $slots = @()
    foreach ($resolution in $Resolutions) {
        $state = $States[$resolution.Spec.Id]
        $deviceId = $null
        if (-not [string]::IsNullOrWhiteSpace([string]$state.DeviceId)) { $deviceId = "sha256:$($state.DeviceId)" }
        $slots += [ordered]@{
            slot_id = $state.SlotId
            room = $state.Room
            mode = ConvertTo-BridgePublicSlotMode $state.BindingMode
            status = ConvertTo-BridgePublicSlotStatus $state.Status
            device_name = $(if ([string]::IsNullOrWhiteSpace([string]$state.DeviceName)) { $null } else { $state.DeviceName })
            device_id = $deviceId
            device_kind = $state.DeviceKind
            last_seen_at = $(if ($null -eq $state.LastSeenAt) { $null } else { Format-BridgePublicTimestamp $state.LastSeenAt })
            last_progress_at = $(if ($null -eq $state.LastProgressAt) { $null } else { Format-BridgePublicTimestamp $state.LastProgressAt })
            last_error = $(if ([string]::IsNullOrWhiteSpace([string]$state.Message)) { $null } else { $state.Message })
            reason_code = $state.ReasonCode
            restart_count = $state.RestartCount
            retry_at = $(if ($state.Status -ne 'backoff') { $null } else { Format-BridgePublicTimestamp $state.NextStartAt })
        }
    }
    $reportStatus = 'scanning'
    $reportMessage = '正在扫描或等待 USB 摄像头。'
    if ($SupervisorStatus -eq 'degraded') {
        $reportStatus = 'error'
        $reportMessage = '宿主机无法枚举 USB 摄像头，正在自动重试。'
    }
    elseif (@($slots | Where-Object { $_.status -eq 'error' }).Count -gt 0) {
        $reportStatus = 'degraded'
        $reportMessage = '至少一路 USB 摄像头桥接异常，系统正在自动恢复。'
    }
    elseif ($slots.Count -gt 0 -and @($slots | Where-Object { $_.status -eq 'streaming' }).Count -eq $slots.Count) {
        $reportStatus = 'ready'
        $reportMessage = '全部已绑定 USB 摄像头正在推流。'
    }
    elseif ($SupervisorStatus -eq 'dry_run') {
        $reportMessage = 'USB 摄像头单次扫描完成。'
    }
    return [ordered]@{
        schema_version = 1
        status = $reportStatus
        auto_discovery = $true
        updated_at = Format-BridgePublicTimestamp (Get-Date)
        message = $reportMessage
        supervisor_status = $SupervisorStatus
        enumerator = $Enumerator
        scan_interval_seconds = $ScanIntervalSeconds
        allow_virtual = $AllowVirtual
        slots = $slots
        devices = $publicDevices
    }
}

function New-BridgeRuntimeState {
    param(
        [Parameter(Mandatory = $true)][string]$SlotId,
        [Parameter(Mandatory = $true)][string]$Room,
        [Parameter(Mandatory = $true)][string]$PrivateWorkPath
    )

    return [pscustomobject]@{
        SlotId = $SlotId
        Room = $Room
        Process = $null
        DeviceSelector = $null
        DeviceId = ''
        DeviceName = ''
        DeviceKind = 'unknown'
        BindingMode = 'auto'
        Status = 'initializing'
        ReasonCode = 'initializing'
        Message = '正在扫描 USB 摄像头。'
        RestartCount = 0
        BackoffSeconds = $RestartDelaySeconds
        NextStartAt = (Get-Date).ToUniversalTime()
        StartedAt = $null
        LastSeenAt = $null
        LastProgressAt = $null
        LastProgressStamp = $null
        ProgressPath = (Join-Path $PrivateWorkPath "$SlotId.progress")
        ErrorPath = (Join-Path $PrivateWorkPath "$SlotId.stderr.tmp")
        ProcessMarkerPath = (Join-Path $PrivateWorkPath "$SlotId.process.json")
    }
}

$script:ResolvedFfmpeg = Resolve-BridgeExecutable $FfmpegPath
$cameraSpecs = @(
    [pscustomobject]@{ Id = 'cam1'; Room = '客厅'; Hint = $Camera1Device },
    [pscustomobject]@{ Id = 'cam2'; Room = '书房'; Hint = $Camera2Device }
)

if ($ListDevices) {
    $scan = Get-BridgeDevices -FfmpegPath $script:ResolvedFfmpeg
    $eligible = @(Get-BridgeEligibleDevices -Devices $scan.Devices -AllowVirtual $AllowVirtual)
    $eligibleMap = @{}
    foreach ($device in $eligible) { $eligibleMap[$device.Selector.ToLowerInvariant()] = $true }
    $rows = @($scan.Devices | ForEach-Object {
        $isEligible = $eligibleMap.ContainsKey($_.Selector.ToLowerInvariant())
        $row = [ordered]@{
            Name = $_.FriendlyName
            DeviceId = "sha256:$($_.PublicId)"
            Kind = Get-BridgeDeviceKind $_
            Eligible = $isEligible
            Reason = Get-BridgeDeviceRejectionReason -Device $_ -IsEligible $isEligible
        }
        if ($ShowRawSelectors) { $row.Selector = $_.Selector }
        [pscustomobject]$row
    })
    if ($rows.Count -eq 0) {
        Write-Warning '未检测到 DirectShow 视频源。'
    }
    else {
        $rows | Format-Table -AutoSize | Out-Host
    }
    exit 0
}

if ($ListOptionsFor) {
    $scan = Get-BridgeDevices -FfmpegPath $script:ResolvedFfmpeg
    $eligible = @(Get-BridgeEligibleDevices -Devices $scan.Devices -AllowVirtual $AllowVirtual)
    $matches = @(Find-BridgeDevicesByHint -Devices $eligible -Hint $ListOptionsFor -ClaimedSelectors @{})
    if ($matches.Count -ne 1) {
        throw "无法把 '$ListOptionsFor' 唯一解析为允许的 USB 摄像头；请先运行 -ListDevices。"
    }
    $result = Invoke-BridgeNativeCapture -Executable $script:ResolvedFfmpeg -Arguments @('-hide_banner', '-list_options', 'true', '-f', 'dshow', '-i', "video=$($matches[0].Selector)")
    Write-Output $result.Text
    exit 0
}

$stateRootFull = [IO.Path]::GetFullPath($StateRoot)
$publicPath = Join-Path $stateRootFull 'public'
$privatePath = Join-Path $stateRootFull 'private'
$privateWorkPath = Join-Path $privatePath 'work'
$statusPath = Join-Path $publicPath 'bridge-status.json'
$bindingsPath = Join-Path $privatePath 'camera-bindings.json'
$script:BridgeLogPath = Join-Path $privatePath 'camera-bridge.log'
New-Item -ItemType Directory -Path $publicPath -Force | Out-Null
Protect-BridgePrivateDirectory -Path $privatePath
New-Item -ItemType Directory -Path $privateWorkPath -Force | Out-Null

if ($ResetBindings) {
    Write-BridgeBindings -Path $bindingsPath -Bindings (New-BridgeBindings)
    Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'warning' -Message '已清空全部摄像头房间绑定。'
    Write-Host '已清空绑定。重新配对时请先只插入客厅摄像头，识别后再插入书房摄像头。'
    exit 0
}
if (-not [string]::IsNullOrWhiteSpace($RebindCamera)) {
    $bindings = Read-BridgeBindings -Path $bindingsPath
    if ($bindings.cameras.ContainsKey($RebindCamera)) { $bindings.cameras.Remove($RebindCamera) }
    Write-BridgeBindings -Path $bindingsPath -Bindings $bindings
    Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'warning' -Message "已清空 $RebindCamera 的摄像头绑定。"
    Write-Host "已清空 $RebindCamera 绑定。请只插入该房间摄像头，监督进程会自动重新绑定。"
    exit 0
}

$baseUrl = Add-BridgeRtspCredentials -BaseUrl $RtspBaseUrl -Username $RtspUsername -Password $RtspPassword
$targets = @{ cam1 = "$baseUrl/cam1"; cam2 = "$baseUrl/cam2" }
$bindings = Read-BridgeBindings -Path $bindingsPath
$bindingStamp = Get-BridgeBindingFileStamp $bindingsPath

if ($DryRun) {
    $scan = Get-BridgeDevices -FfmpegPath $script:ResolvedFfmpeg
    $eligible = @(Get-BridgeEligibleDevices -Devices $scan.Devices -AllowVirtual $AllowVirtual)
    $resolution = Resolve-BridgeBindings -CameraSpecs $cameraSpecs -AllDevices $scan.Devices -EligibleDevices $eligible -Bindings $bindings
    $states = @{}
    foreach ($spec in $cameraSpecs) { $states[$spec.Id] = New-BridgeRuntimeState -SlotId $spec.Id -Room $spec.Room -PrivateWorkPath $privateWorkPath }
    foreach ($item in $resolution.Resolutions) {
        $state = $states[$item.Spec.Id]
        if ($item.Status -eq 'resolved') {
            $state.Status = 'ready'
            $state.ReasonCode = 'dry_run_ready'
            $state.Message = ''
            $state.DeviceId = $item.Device.PublicId
            $state.DeviceName = $item.Device.FriendlyName
            $state.DeviceKind = Get-BridgeDeviceKind $item.Device
            $state.BindingMode = [string]$item.Binding.bindingMode
            $state.LastSeenAt = (Get-Date).ToUniversalTime()
            $preview = Format-BridgeCommandLine -Executable $script:ResolvedFfmpeg -Arguments (New-BridgeCameraArguments -SlotId $item.Spec.Id -DeviceSelector $item.Device.Selector -TargetUrl $targets[$item.Spec.Id])
            Write-Host (ConvertTo-BridgeSanitizedText $preview)
        }
        else {
            $state.Status = $item.Status
            $state.ReasonCode = $item.Status
            $state.Message = $item.Reason
        }
    }
    $publicStatus = New-BridgePublicStatus -SupervisorStatus 'dry_run' -Enumerator $scan.Enumerator -AllDevices $scan.Devices -EligibleDevices $eligible -Resolutions $resolution.Resolutions -States $states
    Write-Output ($publicStatus | ConvertTo-Json -Depth 8)
    exit 0
}

$mutexName = 'Local\FallGuardCameraBridge-' + (Get-BridgePublicDeviceId $stateRootFull).Substring(0, 16)
$mutex = New-Object System.Threading.Mutex($false, $mutexName)
$ownsMutex = $false
try {
    try { $ownsMutex = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (-not $ownsMutex) { throw '摄像头桥已经在运行；为避免重复占用 USB 设备，本次启动已拒绝。' }

    $states = @{
        cam1 = New-BridgeRuntimeState -SlotId 'cam1' -Room '客厅' -PrivateWorkPath $privateWorkPath
        cam2 = New-BridgeRuntimeState -SlotId 'cam2' -Room '书房' -PrivateWorkPath $privateWorkPath
    }
    Clear-StaleBridgeProcesses -PrivateWorkPath $privateWorkPath
    Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'info' -Message "摄像头桥启动；state_root=$stateRootFull allow_virtual=$AllowVirtual"
    Write-Host "摄像头桥正在运行；每 $ScanIntervalSeconds 秒扫描 USB，单路退出或超过 $StallSeconds 秒无帧会自动重启。"
    $scan = $null
    $eligible = @()
    $resolution = $null
    $lastPnpCameraStamp = Get-BridgePresentCameraStamp
    while ($true) {
        try {
            $bindingsChanged = $false
            $currentStamp = Get-BridgeBindingFileStamp $bindingsPath
            if ($currentStamp -ne $bindingStamp) {
                $bindings = Read-BridgeBindings -Path $bindingsPath
                $bindingStamp = $currentStamp
                $bindingsChanged = $true
                Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'info' -Message '检测到外部绑定变更，已重新加载。'
            }
            $pnpCameraStamp = Get-BridgePresentCameraStamp
            $pnpChanged = $pnpCameraStamp -ne $lastPnpCameraStamp
            $allSlotsActive = Test-BridgeAllSlotsActive -States $states
            $shouldEnumerate = $null -eq $resolution -or -not $allSlotsActive -or $pnpChanged -or $bindingsChanged
            if ($shouldEnumerate) {
                $scan = Get-BridgeDevices -FfmpegPath $script:ResolvedFfmpeg
                $eligible = @(Get-BridgeEligibleDevices -Devices $scan.Devices -AllowVirtual $AllowVirtual)
                $resolution = Resolve-BridgeBindings -CameraSpecs $cameraSpecs -AllDevices $scan.Devices -EligibleDevices $eligible -Bindings $bindings
                $lastPnpCameraStamp = $pnpCameraStamp
                if ($resolution.Changed) {
                    $bindings = $resolution.Bindings
                    Write-BridgeBindings -Path $bindingsPath -Bindings $bindings
                    $bindingStamp = Get-BridgeBindingFileStamp $bindingsPath
                    foreach ($item in $resolution.Resolutions | Where-Object { $_.Status -eq 'resolved' }) {
                        Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'info' -Message ("$($item.Spec.Id) 已绑定 '$($item.Device.FriendlyName)' device=sha256:$($item.Device.PublicId) mode=$($item.Binding.bindingMode)")
                    }
                }
            }
            foreach ($item in $resolution.Resolutions) {
                Sync-BridgeCameraState -State $states[$item.Spec.Id] -Resolution $item -TargetUrl $targets[$item.Spec.Id]
            }
            $publicStatus = New-BridgePublicStatus -SupervisorStatus 'running' -Enumerator $scan.Enumerator -AllDevices $scan.Devices -EligibleDevices $eligible -Resolutions $resolution.Resolutions -States $states
            $statusJson = $publicStatus | ConvertTo-Json -Depth 8
            if ([System.Text.Encoding]::UTF8.GetByteCount($statusJson) -gt 65536) {
                throw '公开摄像头状态超过 64KiB 安全上限。'
            }
            Write-BridgeAtomicUtf8 -Path $statusPath -Content $statusJson
        }
        catch {
            Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'error' -Message ("扫描循环失败：$($_.Exception.Message)")
            foreach ($state in $states.Values) {
                if ($null -eq $state.Process) {
                    $state.Status = 'scanner_error'
                    $state.ReasonCode = 'scanner_error'
                    $state.Message = '无法枚举 USB 摄像头，将自动重试。'
                }
            }
            try {
                $fallbackResolutions = @($cameraSpecs | ForEach-Object {
                    [pscustomobject]@{ Spec = $_; Device = $null; Binding = $null; Status = 'scanner_error'; Reason = '无法枚举 USB 摄像头，将自动重试。' }
                })
                $publicStatus = New-BridgePublicStatus -SupervisorStatus 'degraded' -Enumerator 'unavailable' -AllDevices @() -EligibleDevices @() -Resolutions $fallbackResolutions -States $states
                Write-BridgeAtomicUtf8 -Path $statusPath -Content ($publicStatus | ConvertTo-Json -Depth 8)
            }
            catch {
                Write-BridgeRollingLog -Path $script:BridgeLogPath -Level 'error' -Message ("公开状态写入失败：$($_.Exception.Message)")
            }
        }
        Start-Sleep -Seconds $ScanIntervalSeconds
    }
}
finally {
    if ($null -ne (Get-Variable states -ErrorAction SilentlyContinue)) {
        foreach ($state in $states.Values) {
            Stop-BridgeCameraProcess -State $state -Reason 'supervisor_stopped'
        }
    }
    if ($ownsMutex) {
        try { $mutex.ReleaseMutex() } catch {}
    }
    $mutex.Dispose()
}
