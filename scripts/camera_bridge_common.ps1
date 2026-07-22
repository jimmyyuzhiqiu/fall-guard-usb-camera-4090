Set-StrictMode -Version Latest

function Resolve-BridgeExecutable {
    param([Parameter(Mandatory = $true)][string]$Name)

    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $command) {
        throw "找不到 FFmpeg：$Name。请安装 FFmpeg，或通过 FALL_GUARD_FFMPEG_PATH 指定 ffmpeg.exe。"
    }
    return $command.Source
}

function ConvertTo-BridgeNativeArgument {
    param([AllowEmptyString()][string]$Value)

    if ($Value.Length -gt 0 -and $Value.IndexOfAny([char[]]@([char]32, [char]9, [char]34)) -lt 0) {
        return $Value
    }

    $builder = New-Object System.Text.StringBuilder
    [void]$builder.Append('"')
    $slashes = 0
    foreach ($character in $Value.ToCharArray()) {
        if ($character -eq '\') {
            $slashes++
            continue
        }
        if ($character -eq '"') {
            [void]$builder.Append(('\' * (($slashes * 2) + 1)))
            [void]$builder.Append('"')
            $slashes = 0
            continue
        }
        if ($slashes -gt 0) {
            [void]$builder.Append(('\' * $slashes))
            $slashes = 0
        }
        [void]$builder.Append($character)
    }
    if ($slashes -gt 0) {
        [void]$builder.Append(('\' * ($slashes * 2)))
    }
    [void]$builder.Append('"')
    return $builder.ToString()
}

function Format-BridgeCommandLine {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    $quoted = @($Arguments | ForEach-Object { ConvertTo-BridgeNativeArgument $_ })
    return "$(ConvertTo-BridgeNativeArgument $Executable) $($quoted -join ' ')"
}

function Invoke-BridgeNativeCapture {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [int]$TimeoutSeconds = 15
    )

    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $Executable
    $startInfo.Arguments = (@($Arguments | ForEach-Object { ConvertTo-BridgeNativeArgument $_ }) -join ' ')
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $startInfo
    try {
        if (-not $process.Start()) {
            throw "无法启动 $Executable"
        }
        $stdout = $process.StandardOutput.ReadToEnd()
        $stderr = $process.StandardError.ReadToEnd()
        if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
            try { $process.Kill() } catch {}
            throw "命令执行超过 ${TimeoutSeconds}s：$Executable"
        }
        return [pscustomobject]@{
            ExitCode = $process.ExitCode
            StdOut = $stdout
            StdErr = $stderr
            Text = (($stdout, $stderr) -join [Environment]::NewLine)
        }
    }
    finally {
        $process.Dispose()
    }
}

function Get-BridgePublicDeviceId {
    param([Parameter(Mandatory = $true)][string]$Selector)

    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Selector.ToLowerInvariant())
        $hash = $sha.ComputeHash($bytes)
        return (($hash | ForEach-Object { $_.ToString('x2') }) -join '')
    }
    finally {
        $sha.Dispose()
    }
}

function Test-BridgeVirtualName {
    param([AllowEmptyString()][string]$FriendlyName)

    return $FriendlyName -match '(?i)(virtual|obs|todesk|webcastmate|nexthuman)'
}

function New-BridgeDeviceRecord {
    param(
        [Parameter(Mandatory = $true)][string]$FriendlyName,
        [Parameter(Mandatory = $true)][string]$Selector,
        [Parameter(Mandatory = $true)][string]$Kinds
    )

    $selectorLower = $Selector.ToLowerInvariant()
    $isVideo = $Kinds -match '(?i)(^|[,/ ])video($|[,/ ])'
    $isPhysicalUsb = $selectorLower.StartsWith('@device_pnp_') -and ($selectorLower.Contains('usb#') -or $selectorLower.Contains('usb\'))
    $isNameExcluded = Test-BridgeVirtualName $FriendlyName
    return [pscustomobject]@{
        FriendlyName = $FriendlyName.Trim()
        Selector = $Selector.Trim()
        Kinds = $Kinds.Trim()
        IsVideo = [bool]$isVideo
        IsPhysicalUsb = [bool]$isPhysicalUsb
        IsNameExcluded = [bool]$isNameExcluded
        PublicId = Get-BridgePublicDeviceId $Selector
    }
}

function ConvertFrom-BridgeDshowSourcesText {
    param([AllowEmptyString()][string]$Text)

    $devices = @()
    foreach ($line in ($Text -split "`r?`n")) {
        if ($line -match '(?<selector>@device_(?:pnp|sw|cm)_.+?)\s+\[(?<name>.*)\]\s+\((?<kinds>[^)]*)\)\s*$') {
            $record = New-BridgeDeviceRecord -FriendlyName $Matches.name -Selector $Matches.selector -Kinds $Matches.kinds
            if ($record.IsVideo) {
                $devices += $record
            }
        }
    }
    return @(Get-BridgeUniqueDevices $devices)
}

function ConvertFrom-BridgeDshowListText {
    param([AllowEmptyString()][string]$Text)

    $devices = @()
    $pending = $null
    foreach ($line in ($Text -split "`r?`n")) {
        if ($line -match '"(?<name>[^"]+)"\s+\((?<kinds>[^)]*)\)\s*$') {
            $pending = [pscustomobject]@{ FriendlyName = $Matches.name; Kinds = $Matches.kinds }
            continue
        }
        if ($null -ne $pending -and $line -match 'Alternative name\s+"(?<selector>@device_(?:pnp|sw|cm)_.+)"\s*$') {
            $record = New-BridgeDeviceRecord -FriendlyName $pending.FriendlyName -Selector $Matches.selector -Kinds $pending.Kinds
            if ($record.IsVideo) {
                $devices += $record
            }
            $pending = $null
        }
    }
    return @(Get-BridgeUniqueDevices $devices)
}

function Get-BridgeUniqueDevices {
    param([object[]]$Devices)

    $seen = @{}
    $result = @()
    foreach ($device in @($Devices)) {
        $key = $device.Selector.ToLowerInvariant()
        if (-not $seen.ContainsKey($key)) {
            $seen[$key] = $true
            $result += $device
        }
    }
    return @($result)
}

function Get-BridgeEligibleDevices {
    param(
        [object[]]$Devices,
        [bool]$AllowVirtual = $false
    )

    if ($AllowVirtual) {
        return @($Devices | Where-Object { $_.IsVideo })
    }
    return @($Devices | Where-Object { $_.IsVideo -and $_.IsPhysicalUsb -and -not $_.IsNameExcluded })
}

function Get-BridgeDevices {
    param([Parameter(Mandatory = $true)][string]$FfmpegPath)

    $sourceResult = Invoke-BridgeNativeCapture -Executable $FfmpegPath -Arguments @('-hide_banner', '-sources', 'dshow')
    $devices = @(ConvertFrom-BridgeDshowSourcesText $sourceResult.Text)
    if ($sourceResult.ExitCode -eq 0 -and $devices.Count -gt 0) {
        return [pscustomobject]@{ Devices = $devices; Enumerator = 'sources' }
    }

    $listResult = Invoke-BridgeNativeCapture -Executable $FfmpegPath -Arguments @('-hide_banner', '-list_devices', 'true', '-f', 'dshow', '-i', 'dummy')
    $devices = @(ConvertFrom-BridgeDshowListText $listResult.Text)
    return [pscustomobject]@{ Devices = $devices; Enumerator = 'list_devices' }
}

function Test-BridgePlaceholder {
    param([AllowNull()][AllowEmptyString()][string]$Value)

    if ([string]::IsNullOrWhiteSpace($Value)) { return $true }
    return $Value.Trim() -match '^(?i)(CHANGE_ME|AUTO(?:MATIC)?|UNCONFIGURED)'
}

function New-BridgeBindings {
    return [ordered]@{
        schemaVersion = 1
        updatedAt = (Get-Date).ToUniversalTime().ToString('o')
        cameras = @{}
    }
}

function Copy-BridgeBindings {
    param([Parameter(Mandatory = $true)]$Bindings)

    $copy = New-BridgeBindings
    foreach ($cameraId in @($Bindings.cameras.Keys)) {
        $source = $Bindings.cameras[$cameraId]
        $copy.cameras[$cameraId] = [ordered]@{
            selector = [string]$source.selector
            friendlyName = [string]$source.friendlyName
            publicDeviceId = [string]$source.publicDeviceId
            boundAt = [string]$source.boundAt
            bindingMode = [string]$source.bindingMode
        }
    }
    return $copy
}

function Read-BridgeBindings {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return New-BridgeBindings
    }
    try {
        $parsed = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
        $bindings = New-BridgeBindings
        if ($parsed.PSObject.Properties.Name -contains 'updatedAt') {
            $bindings.updatedAt = [string]$parsed.updatedAt
        }
        if ($parsed.PSObject.Properties.Name -contains 'cameras' -and $null -ne $parsed.cameras) {
            foreach ($property in $parsed.cameras.PSObject.Properties) {
                $value = $property.Value
                if ($null -ne $value -and $value.PSObject.Properties.Name -contains 'selector' -and -not [string]::IsNullOrWhiteSpace([string]$value.selector)) {
                    $friendlyName = ''
                    $publicDeviceId = Get-BridgePublicDeviceId ([string]$value.selector)
                    $boundAt = ''
                    $bindingMode = 'persisted'
                    if ($value.PSObject.Properties.Name -contains 'friendlyName') { $friendlyName = [string]$value.friendlyName }
                    if ($value.PSObject.Properties.Name -contains 'publicDeviceId' -and -not [string]::IsNullOrWhiteSpace([string]$value.publicDeviceId)) { $publicDeviceId = [string]$value.publicDeviceId }
                    if ($value.PSObject.Properties.Name -contains 'boundAt') { $boundAt = [string]$value.boundAt }
                    if ($value.PSObject.Properties.Name -contains 'bindingMode') { $bindingMode = [string]$value.bindingMode }
                    $bindings.cameras[$property.Name] = [ordered]@{
                        selector = [string]$value.selector
                        friendlyName = $friendlyName
                        publicDeviceId = $publicDeviceId
                        boundAt = $boundAt
                        bindingMode = $bindingMode
                    }
                }
            }
        }
        return $bindings
    }
    catch {
        throw "无法读取摄像头绑定文件：$Path。$($_.Exception.Message)"
    }
}

function Write-BridgeAtomicUtf8 {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )

    $directory = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    $temporary = Join-Path $directory ('.{0}.{1}.tmp' -f ([IO.Path]::GetFileName($Path)), [Guid]::NewGuid().ToString('N'))
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($temporary, $Content, $encoding)
    try {
        if (Test-Path -LiteralPath $Path) {
            # Windows PowerShell 5.1 converts a plain $null string argument to
            # "". NullString preserves a real null backup path for File.Replace.
            [IO.File]::Replace($temporary, $Path, [System.Management.Automation.Language.NullString]::Value)
        }
        else {
            [IO.File]::Move($temporary, $Path)
        }
    }
    finally {
        if (Test-Path -LiteralPath $temporary) {
            Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue
        }
    }
}

function Write-BridgeBindings {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)]$Bindings
    )

    $Bindings.updatedAt = (Get-Date).ToUniversalTime().ToString('o')
    Write-BridgeAtomicUtf8 -Path $Path -Content ($Bindings | ConvertTo-Json -Depth 8)
}

function Get-BridgeDuplicateSelectors {
    param([Parameter(Mandatory = $true)]$Bindings)

    $counts = @{}
    foreach ($cameraId in @($Bindings.cameras.Keys)) {
        $selector = [string]$Bindings.cameras[$cameraId].selector
        if ([string]::IsNullOrWhiteSpace($selector)) { continue }
        $key = $selector.ToLowerInvariant()
        if (-not $counts.ContainsKey($key)) { $counts[$key] = 0 }
        $counts[$key]++
    }
    return @($counts.Keys | Where-Object { $counts[$_] -gt 1 })
}

function Find-BridgeDevicesByHint {
    param(
        [object[]]$Devices,
        [Parameter(Mandatory = $true)][string]$Hint,
        [hashtable]$ClaimedSelectors
    )

    $trimmed = $Hint.Trim()
    return @($Devices | Where-Object {
        $key = $_.Selector.ToLowerInvariant()
        (-not $ClaimedSelectors.ContainsKey($key)) -and (
            $_.Selector.Equals($trimmed, [System.StringComparison]::OrdinalIgnoreCase) -or
            $_.FriendlyName.Equals($trimmed, [System.StringComparison]::OrdinalIgnoreCase)
        )
    })
}

function Resolve-BridgeBindings {
    param(
        [Parameter(Mandatory = $true)][object[]]$CameraSpecs,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][object[]]$AllDevices,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][object[]]$EligibleDevices,
        [Parameter(Mandatory = $true)]$Bindings
    )

    $working = Copy-BridgeBindings $Bindings
    $changed = $false
    $claimed = @{}
    $resultById = @{}
    $deviceBySelector = @{}
    foreach ($device in @($EligibleDevices)) {
        $deviceBySelector[$device.Selector.ToLowerInvariant()] = $device
    }
    $duplicates = @(Get-BridgeDuplicateSelectors $working)
    $duplicateMap = @{}
    foreach ($duplicate in $duplicates) { $duplicateMap[$duplicate] = $true }
    $missingPersistedBinding = $false

    foreach ($spec in $CameraSpecs) {
        if (-not $working.cameras.ContainsKey($spec.Id)) { continue }
        $binding = $working.cameras[$spec.Id]
        $key = ([string]$binding.selector).ToLowerInvariant()
        if ($duplicateMap.ContainsKey($key)) {
            $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $null; Binding = $binding; Status = 'duplicate_binding'; Reason = '两个房间指向了同一摄像头，已拒绝启动。' }
            continue
        }
        if ($deviceBySelector.ContainsKey($key) -and -not $claimed.ContainsKey($key)) {
            $device = $deviceBySelector[$key]
            $claimed[$key] = $true
            if ([string]$binding.friendlyName -ne $device.FriendlyName) {
                $binding.friendlyName = $device.FriendlyName
                $changed = $true
            }
            $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $device; Binding = $binding; Status = 'resolved'; Reason = '已按持久绑定找到 USB 摄像头。' }
        }
        else {
            $missingPersistedBinding = $true
            $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $null; Binding = $binding; Status = 'waiting_for_bound_device'; Reason = '等待已绑定的 USB 摄像头插入。' }
        }
    }

    foreach ($spec in $CameraSpecs) {
        if ($resultById.ContainsKey($spec.Id)) { continue }
        $hint = [string]$spec.Hint
        if (Test-BridgePlaceholder $hint) { continue }

        $matches = @(Find-BridgeDevicesByHint -Devices $EligibleDevices -Hint $hint -ClaimedSelectors $claimed)
        if ($matches.Count -eq 1) {
            $device = $matches[0]
            $key = $device.Selector.ToLowerInvariant()
            $binding = [ordered]@{
                selector = $device.Selector
                friendlyName = $device.FriendlyName
                publicDeviceId = $device.PublicId
                boundAt = (Get-Date).ToUniversalTime().ToString('o')
                bindingMode = 'configured_hint'
            }
            $working.cameras[$spec.Id] = $binding
            $claimed[$key] = $true
            $changed = $true
            $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $device; Binding = $binding; Status = 'resolved'; Reason = '已按配置名称建立稳定绑定。' }
        }
        elseif ($matches.Count -gt 1) {
            $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $null; Binding = $null; Status = 'ambiguous_device_name'; Reason = '检测到多个同名摄像头，需要逐只插入完成配对。' }
        }
        else {
            $allMatches = @(Find-BridgeDevicesByHint -Devices $AllDevices -Hint $hint -ClaimedSelectors @{})
            $eligibleMatchesIncludingClaimed = @(Find-BridgeDevicesByHint -Devices $EligibleDevices -Hint $hint -ClaimedSelectors @{})
            $status = 'configured_device_not_found'
            $reason = '未找到配置的实体 USB 摄像头。'
            if ($eligibleMatchesIncludingClaimed.Count -gt 0) {
                $status = 'device_already_bound'
                $reason = '该摄像头已绑定到另一个房间，已拒绝重复使用。'
            }
            elseif ($allMatches.Count -gt 0) {
                $status = 'virtual_or_non_usb_rejected'
                $reason = '配置匹配到虚拟或非 USB 视频源，默认安全策略已拒绝。'
            }
            $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $null; Binding = $null; Status = $status; Reason = $reason }
        }
    }

    $unresolvedWithoutHint = @($CameraSpecs | Where-Object { -not $resultById.ContainsKey($_.Id) })
    $unclaimedDevices = @($EligibleDevices | Where-Object { -not $claimed.ContainsKey($_.Selector.ToLowerInvariant()) })
    if ($unresolvedWithoutHint.Count -gt 0 -and -not $missingPersistedBinding -and $unclaimedDevices.Count -eq 1) {
        $spec = $unresolvedWithoutHint[0]
        $device = $unclaimedDevices[0]
        $key = $device.Selector.ToLowerInvariant()
        $binding = [ordered]@{
            selector = $device.Selector
            friendlyName = $device.FriendlyName
            publicDeviceId = $device.PublicId
            boundAt = (Get-Date).ToUniversalTime().ToString('o')
            bindingMode = 'sequential_auto'
        }
        $working.cameras[$spec.Id] = $binding
        $claimed[$key] = $true
        $changed = $true
        $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $device; Binding = $binding; Status = 'resolved'; Reason = '已将唯一新插入的 USB 摄像头绑定到该房间。' }
    }

    $unclaimedDevices = @($EligibleDevices | Where-Object { -not $claimed.ContainsKey($_.Selector.ToLowerInvariant()) })

    foreach ($spec in $CameraSpecs) {
        if ($resultById.ContainsKey($spec.Id)) { continue }
        $status = 'pairing_required'
        $reason = '请逐只插入摄像头：先客厅、再书房，以建立稳定绑定。'
        if ($missingPersistedBinding) {
            $status = 'pairing_blocked_by_missing_camera'
            $reason = '已有绑定摄像头缺席，为防止房间串换，不会自动绑定新设备。'
        }
        elseif ($unclaimedDevices.Count -eq 0) {
            $status = 'waiting_for_usb'
            $reason = '等待实体 USB 摄像头插入。'
        }
        $resultById[$spec.Id] = [pscustomobject]@{ Spec = $spec; Device = $null; Binding = $null; Status = $status; Reason = $reason }
    }

    $orderedResults = @($CameraSpecs | ForEach-Object { $resultById[$_.Id] })
    return [pscustomobject]@{
        Bindings = $working
        Resolutions = $orderedResults
        Changed = $changed
        DuplicateSelectors = $duplicates
    }
}

function Protect-BridgePrivateDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
    try {
        $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl = New-Object System.Security.AccessControl.DirectorySecurity
        $acl.SetAccessRuleProtection($true, $false)
        $inheritance = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
        $propagation = [System.Security.AccessControl.PropagationFlags]::None
        $allow = [System.Security.AccessControl.AccessControlType]::Allow
        $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', $inheritance, $propagation, $allow)
        $acl.AddAccessRule($rule)
        Set-Acl -LiteralPath $Path -AclObject $acl
    }
    catch {
        # Some managed/domain systems prohibit ACL replacement. The caller still
        # keeps raw identifiers out of the public status file.
    }
}

function ConvertTo-BridgeSanitizedText {
    param([AllowNull()][AllowEmptyString()][string]$Text)

    if ([string]::IsNullOrEmpty($Text)) { return '' }
    $sanitized = $Text -replace '(?i)rtsp://[^\s/@:]+:[^\s/@]+@', 'rtsp://***:***@'
    $sanitized = $sanitized -replace '(?i)@device_(?:pnp|sw|cm)_[^\s"]+', '[device-selector]'
    return $sanitized
}

function Write-BridgeRollingLog {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Level,
        [Parameter(Mandatory = $true)][string]$Message,
        [int64]$MaxBytes = 2097152,
        [int]$ArchiveCount = 3
    )

    $directory = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $directory)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
    if ((Test-Path -LiteralPath $Path) -and (Get-Item -LiteralPath $Path).Length -ge $MaxBytes) {
        for ($index = $ArchiveCount; $index -ge 1; $index--) {
            $source = if ($index -eq 1) { $Path } else { "$Path.$($index - 1)" }
            $target = "$Path.$index"
            if (Test-Path -LiteralPath $source) {
                Move-Item -LiteralPath $source -Destination $target -Force
            }
        }
    }
    $safe = (ConvertTo-BridgeSanitizedText $Message) -replace '[\r\n]+', ' '
    Add-Content -LiteralPath $Path -Encoding UTF8 -Value ('{0} [{1}] {2}' -f (Get-Date).ToUniversalTime().ToString('o'), $Level.ToUpperInvariant(), $safe)
}
