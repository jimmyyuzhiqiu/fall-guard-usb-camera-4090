[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$TaskName = "FallGuard-CameraBridge",
    [string]$EnvFile = (Join-Path (Split-Path $PSScriptRoot -Parent) ".env"),
    [switch]$Uninstall,
    [switch]$NoStart
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        if ($PSCmdlet.ShouldProcess($TaskName, "删除摄像头桥计划任务")) {
            Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Host "已删除计划任务：$TaskName"
        }
    }
    else {
        Write-Host "计划任务不存在：$TaskName"
    }
    exit 0
}

if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "找不到环境文件：$EnvFile。请先复制并填写 .env。"
}

$launcher = Join-Path $PSScriptRoot "start_camera_bridge.ps1"
$projectRoot = Split-Path $PSScriptRoot -Parent
$powerShellCommand = Get-Command "powershell.exe" -ErrorAction Stop
$currentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name

$taskArguments = '-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -EnvFile "{1}"' -f $launcher, (Resolve-Path $EnvFile)
$action = New-ScheduledTaskAction `
    -Execute $powerShellCommand.Source `
    -Argument $taskArguments `
    -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited

if ($PSCmdlet.ShouldProcess($TaskName, "注册当前用户登录时启动的摄像头桥")) {
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Description "Fall Guard: publish two Windows DirectShow USB cameras to local MediaMTX" `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Force | Out-Null
    Write-Host "已注册计划任务：$TaskName"
    Write-Host "它在用户 '$currentUser' 登录时启动；DirectShow 摄像头需要交互式用户会话。"
    if (-not $NoStart) {
        Start-ScheduledTask -TaskName $TaskName
        Write-Host "已立即启动；可用 Get-ScheduledTask -TaskName '$TaskName' 查看状态。"
    }
    else {
        Write-Host "尚未立即启动；可运行 Start-ScheduledTask -TaskName '$TaskName'。"
    }
}
