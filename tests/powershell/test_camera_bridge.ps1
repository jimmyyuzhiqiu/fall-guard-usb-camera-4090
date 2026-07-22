[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
. (Join-Path $projectRoot 'scripts\camera_bridge_common.ps1')

$script:Passed = 0
$script:Failed = 0

function Assert-BridgeTest {
    param(
        [Parameter(Mandatory = $true)][bool]$Condition,
        [Parameter(Mandatory = $true)][string]$Name
    )
    if ($Condition) {
        $script:Passed++
        Write-Host "PASS $Name"
    }
    else {
        $script:Failed++
        Write-Host "FAIL $Name" -ForegroundColor Red
    }
}

function New-TestSpecs {
    param([string]$Cam1Hint = '', [string]$Cam2Hint = '')
    return @(
        [pscustomobject]@{ Id = 'cam1'; Room = 'Living room'; Hint = $Cam1Hint },
        [pscustomobject]@{ Id = 'cam2'; Room = 'Study'; Hint = $Cam2Hint }
    )
}

$sourcesText = Get-Content -LiteralPath (Join-Path $projectRoot 'tests\fixtures\dshow_sources_mixed.txt') -Raw -Encoding UTF8
$listText = Get-Content -LiteralPath (Join-Path $projectRoot 'tests\fixtures\dshow_list_devices_mixed.txt') -Raw -Encoding UTF8
$sourceDevices = @(ConvertFrom-BridgeDshowSourcesText $sourcesText)
$listDevices = @(ConvertFrom-BridgeDshowListText $listText)
$eligible = @(Get-BridgeEligibleDevices -Devices $sourceDevices -AllowVirtual $false)

Assert-BridgeTest ($sourceDevices.Count -eq 4) 'sources parser returns video devices only'
Assert-BridgeTest ($listDevices.Count -eq 3) 'list_devices fallback parser returns video devices only'
Assert-BridgeTest ($eligible.Count -eq 2) 'default policy allows only physical USB video devices'
Assert-BridgeTest (@($eligible | Where-Object { $_.FriendlyName -eq 'OBS Virtual Camera' }).Count -eq 0) 'virtual camera is excluded'
Assert-BridgeTest ($eligible[0].FriendlyName -eq $eligible[1].FriendlyName -and $eligible[0].Selector -ne $eligible[1].Selector) 'same-name cameras retain unique alternative selectors'
Assert-BridgeTest ($eligible[0].PublicId -match '^[0-9a-f]{64}$') 'public device id is a full SHA-256 hex digest'

$virtualResult = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs -Cam1Hint 'OBS Virtual Camera') -AllDevices $sourceDevices -EligibleDevices $eligible -Bindings (New-BridgeBindings)
Assert-BridgeTest ($virtualResult.Resolutions[0].Status -eq 'virtual_or_non_usb_rejected') 'explicit virtual-camera hint remains rejected by default'

$ambiguousResult = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs -Cam1Hint 'USB Camera') -AllDevices $sourceDevices -EligibleDevices $eligible -Bindings (New-BridgeBindings)
Assert-BridgeTest ($ambiguousResult.Resolutions[0].Status -eq 'ambiguous_device_name') 'duplicate friendly names require pairing'

$firstOnly = @($eligible[0])
$firstScan = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs) -AllDevices $firstOnly -EligibleDevices $firstOnly -Bindings (New-BridgeBindings)
Assert-BridgeTest ($firstScan.Resolutions[0].Status -eq 'resolved' -and $firstScan.Resolutions[0].Device.Selector -eq $eligible[0].Selector) 'first sequential insertion binds cam1'
Assert-BridgeTest ($firstScan.Resolutions[1].Status -eq 'waiting_for_usb') 'cam2 waits for the second sequential insertion'

$repeatScan = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs) -AllDevices $firstOnly -EligibleDevices $firstOnly -Bindings $firstScan.Bindings
Assert-BridgeTest ($repeatScan.Resolutions[0].Device.Selector -eq $eligible[0].Selector -and -not $repeatScan.Changed) 'persisted cam1 binding is stable across rescans'

$secondScan = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs) -AllDevices $eligible -EligibleDevices $eligible -Bindings $firstScan.Bindings
Assert-BridgeTest ($secondScan.Resolutions[0].Device.Selector -eq $eligible[0].Selector) 'cam1 does not swap when cam2 appears'
Assert-BridgeTest ($secondScan.Resolutions[1].Status -eq 'resolved' -and $secondScan.Resolutions[1].Device.Selector -eq $eligible[1].Selector) 'second sequential insertion binds cam2'

$duplicateBindings = Copy-BridgeBindings $secondScan.Bindings
$duplicateBindings.cameras.cam2.selector = $duplicateBindings.cameras.cam1.selector
$duplicateBindings.cameras.cam2.publicDeviceId = $duplicateBindings.cameras.cam1.publicDeviceId
$duplicateResult = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs) -AllDevices $eligible -EligibleDevices $eligible -Bindings $duplicateBindings
Assert-BridgeTest ($duplicateResult.DuplicateSelectors.Count -eq 1) 'duplicate persisted selector is detected'
Assert-BridgeTest (@($duplicateResult.Resolutions | Where-Object { $_.Status -eq 'duplicate_binding' }).Count -eq 2) 'duplicate persisted selector starts neither slot'

$sameSelectorResult = Resolve-BridgeBindings -CameraSpecs (New-TestSpecs -Cam1Hint $eligible[0].Selector -Cam2Hint $eligible[0].Selector) -AllDevices $eligible -EligibleDevices $eligible -Bindings (New-BridgeBindings)
Assert-BridgeTest ($sameSelectorResult.Resolutions[0].Status -eq 'resolved' -and $sameSelectorResult.Resolutions[1].Status -eq 'device_already_bound') 'same explicit selector cannot be assigned twice'

$secretText = 'ffmpeg rtsp://publisher:supersecret@127.0.0.1:8554/cam1 @device_pnp_\\?\usb#vid_1234#secret'
$safeText = ConvertTo-BridgeSanitizedText $secretText
Assert-BridgeTest (-not $safeText.Contains('supersecret') -and -not $safeText.Contains('@device_pnp_')) 'log sanitizer removes credentials and raw PnP selectors'

$taskScript = Get-Content -LiteralPath (Join-Path $projectRoot 'scripts\install_camera_bridge_task.ps1') -Raw -Encoding UTF8
Assert-BridgeTest ($taskScript.Contains('-RunLevel Limited') -and $taskScript.Contains('-StartWhenAvailable')) 'scheduled task uses least privilege and start-when-available'

$ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($ffmpeg) {
    $contractRoot = Join-Path $env:TEMP ('fallguard-camera-contract-' + [Guid]::NewGuid().ToString('N'))
    try {
        $bridgeScript = Join-Path $projectRoot 'scripts\camera_bridge.ps1'
        $output = & powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File $bridgeScript -DryRun -StateRoot $contractRoot -Camera1Device '__missing_cam1__' -Camera2Device '__missing_cam2__'
        Assert-BridgeTest ($LASTEXITCODE -eq 0) 'dry-run scan exits successfully'
        $jsonText = $output -join [Environment]::NewLine
        $contract = $jsonText | ConvertFrom-Json
        Assert-BridgeTest ($contract.PSObject.Properties.Name -contains 'slots' -and $contract.slots.Count -eq 2) 'public contract exposes two slots'
        Assert-BridgeTest ($contract.PSObject.Properties.Name -contains 'devices') 'public contract exposes sanitized device inventory'
        Assert-BridgeTest ($contract.status -in @('not_reporting', 'scanning', 'ready', 'degraded', 'error', 'stale') -and $contract.auto_discovery -eq $true) 'public report status matches backend enum'
        Assert-BridgeTest ($contract.slots[0].PSObject.Properties.Name -contains 'slot_id' -and $contract.slots[0].PSObject.Properties.Name -contains 'device_kind') 'slot contract contains backend-required fields'
        Assert-BridgeTest (@($contract.slots | Where-Object { $_.mode -notin @('auto', 'explicit') -or $_.status -notin @('streaming', 'starting', 'waiting', 'error', 'disabled') }).Count -eq 0) 'public slot modes and statuses match backend enums'
        Assert-BridgeTest ([DateTimeOffset]::Parse($contract.updated_at).Offset -eq [TimeSpan]::Zero) 'public updated_at carries UTC timezone'
        Assert-BridgeTest ([Text.Encoding]::UTF8.GetByteCount($jsonText) -le 65536) 'public JSON remains within 64KiB'
        Assert-BridgeTest (-not $jsonText.Contains('@device_') -and -not $jsonText.Contains('rtsp://') -and -not $jsonText.Contains('stderr') -and -not $jsonText.Contains('"pid"')) 'public JSON excludes raw selector, URL, stderr, and PID'
        Assert-BridgeTest (@($contract.devices | Where-Object { $_.id -notmatch '^sha256:[0-9a-f]{64}$' }).Count -eq 0) 'public inventory uses full SHA-256 device ids'
    }
    finally {
        $contractFull = [IO.Path]::GetFullPath($contractRoot)
        $tempFull = [IO.Path]::GetFullPath($env:TEMP)
        if ($contractFull.StartsWith($tempFull, [StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $contractFull)) {
            Remove-Item -LiteralPath $contractFull -Recurse -Force
        }
    }
}
else {
    Write-Host 'SKIP dry-run contract test (ffmpeg not installed)'
}

$tempRoot = Join-Path $env:TEMP ('fallguard-camera-bridge-test-' + [Guid]::NewGuid().ToString('N'))
$tempStatus = Join-Path $tempRoot 'bridge-status.json'
try {
    Write-BridgeAtomicUtf8 -Path $tempStatus -Content '{"ok":true}'
    Assert-BridgeTest ((Get-Content -LiteralPath $tempStatus -Raw -Encoding UTF8) -eq '{"ok":true}') 'atomic UTF-8 status writer produces complete JSON'
    Write-BridgeAtomicUtf8 -Path $tempStatus -Content '{"ok":false,"sequence":2}'
    Assert-BridgeTest ((Get-Content -LiteralPath $tempStatus -Raw -Encoding UTF8) -eq '{"ok":false,"sequence":2}') 'atomic UTF-8 status writer replaces an existing file on PowerShell 5.1'
    Assert-BridgeTest (@(Get-ChildItem -LiteralPath $tempRoot -Force | Where-Object { $_.Name -like '*.tmp' -or $_.Name -like '*.bak' }).Count -eq 0) 'atomic UTF-8 status writer removes temporary replacement files'
}
finally {
    $testFull = [IO.Path]::GetFullPath($tempRoot)
    $tempFull = [IO.Path]::GetFullPath($env:TEMP)
    if ($testFull.StartsWith($tempFull, [StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $testFull)) {
        Remove-Item -LiteralPath $testFull -Recurse -Force
    }
}

Write-Host "RESULT passed=$script:Passed failed=$script:Failed"
if ($script:Failed -gt 0) { exit 1 }
exit 0
