#requires -Version 5.1
<#
.SYNOPSIS
Installs HashCode for the current Windows user without administrator rights.

.DESCRIPTION
Host this script over HTTPS at https://YOUR-DOMAIN.com/install.ps1 and run:

    irm https://YOUR-DOMAIN.com/install.ps1 | iex

The script checks Windows architecture and Python 3.14+, installs uv from its
official GitHub release if necessary (validating the published SHA-256
checksum), installs the published hashcode-cli package into an isolated uv
tool environment, adds the tool bin directory to the user PATH only when
needed, verifies `hashcode --version` and `hashcode --help`, and prints usage.

No administrator privileges are required. Existing user configuration under
%APPDATA%\hashcode is never modified or deleted.
#>
[CmdletBinding()]
param(
    [string]$Version = $env:HASHCODE_VERSION,
    [string]$UvVersion = $(if ($env:HASHCODE_UV_VERSION) { $env:HASHCODE_UV_VERSION } else { '0.13.7' }),
    [switch]$SkipPathUpdate
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:DefaultUvVersion = '0.13.7'
$script:HashCodePackageName = 'hashcode-cli'
$script:OfficialPyPiIndex = 'https://pypi.org/simple'
$script:UvReleaseBaseUrl = 'https://github.com/astral-sh/uv/releases/download'
$script:LastCommandExitCode = 0

function Test-IsWindows {
    $isWindowsVariable = Get-Variable -Name IsWindows -ErrorAction SilentlyContinue
    if ($null -ne $isWindowsVariable) {
        return [bool]$isWindowsVariable.Value
    }
    return ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT)
}

function Assert-IsWindows {
    if (-not (Test-IsWindows)) {
        throw 'HashCode installer supports Windows only.'
    }
}

function Get-NormalizedPathEntry {
    param([string]$Entry)
    if ($null -eq $Entry) {
        return ''
    }
    return $Entry.Trim().Trim('"').TrimEnd('\', '/')
}

function Test-PathListContains {
    param(
        [string]$PathValue,
        [string]$Entry
    )
    if ([string]::IsNullOrWhiteSpace($Entry)) {
        return $false
    }
    $normalizedEntry = Get-NormalizedPathEntry -Entry $Entry
    foreach ($part in ($PathValue -split ';')) {
        if ([string]::IsNullOrWhiteSpace($part)) {
            continue
        }
        if ((Get-NormalizedPathEntry -Entry $part) -ieq $normalizedEntry) {
            return $true
        }
    }
    return $false
}

function Merge-PathEntry {
    param(
        [string]$PathValue,
        [string]$Entry
    )
    if ([string]::IsNullOrWhiteSpace($Entry)) {
        throw 'PATH entry cannot be empty.'
    }
    if (Test-PathListContains -PathValue $PathValue -Entry $Entry) {
        return $PathValue
    }
    if ([string]::IsNullOrEmpty($PathValue)) {
        return $Entry
    }
    if ($PathValue.EndsWith(';')) {
        return $PathValue + $Entry
    }
    return $PathValue + ';' + $Entry
}

function Get-WindowsArchitecture {
    param(
        [string]$Architecture = $env:PROCESSOR_ARCHITECTURE,
        [string]$NativeArchitecture = $env:PROCESSOR_ARCHITEW6432
    )
    $value = if (-not [string]::IsNullOrWhiteSpace($NativeArchitecture)) {
        $NativeArchitecture
    } else {
        $Architecture
    }
    if ([string]::IsNullOrWhiteSpace($value)) {
        return 'unsupported'
    }
    switch ($value.ToUpperInvariant()) {
        'AMD64' { return 'x64' }
        'X64' { return 'x64' }
        'ARM64' { return 'arm64' }
        default { return 'unsupported' }
    }
}

function Get-UvReleaseAssetName {
    param([string]$Architecture)
    switch ($Architecture) {
        'x64' { return 'uv-x86_64-pc-windows-msvc.zip' }
        'arm64' { return 'uv-aarch64-pc-windows-msvc.zip' }
        default {
            throw "Unsupported Windows architecture '$Architecture'. HashCode supports x64 and ARM64."
        }
    }
}

function Test-CompatiblePythonVersion {
    param([string]$VersionText)
    if ([string]::IsNullOrWhiteSpace($VersionText)) {
        return $false
    }
    $match = [regex]::Match($VersionText, '(\d+)\.(\d+)')
    if (-not $match.Success) {
        return $false
    }
    $major = [int]$match.Groups[1].Value
    $minor = [int]$match.Groups[2].Value
    return ($major -gt 3) -or ($major -eq 3 -and $minor -ge 14)
}

function Test-PythonExecutable {
    param(
        [string]$Executable,
        [string[]]$PrefixArguments = @()
    )
    if ([string]::IsNullOrWhiteSpace($Executable)) {
        return $null
    }
    try {
        $previousErrorActionPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $probeArguments = @($PrefixArguments) + @(
            '-c',
            'import sys; print(sys.executable); print(sys.version_info.major, sys.version_info.minor, sep=chr(46))'
        )
        $output = & $Executable @probeArguments 2>$null
        $probeExitCode = $LASTEXITCODE
        $ErrorActionPreference = $previousErrorActionPreference
        if ($probeExitCode -ne 0) {
            return $null
        }
        $lines = @($output | ForEach-Object { $_.ToString().Trim() } | Where-Object { $_ })
        if ($lines.Count -lt 2) {
            return $null
        }
        if (-not (Test-CompatiblePythonVersion -VersionText $lines[$lines.Count - 1])) {
            return $null
        }
        return $lines[0]
    } catch {
        return $null
    } finally {
        if (Get-Variable -Name previousErrorActionPreference -Scope Local -ErrorAction SilentlyContinue) {
            $ErrorActionPreference = $previousErrorActionPreference
        }
    }
}

function Find-CompatiblePython {
    param([string[]]$CandidateCommands = @('py.exe', 'python.exe'))
    foreach ($commandName in $CandidateCommands) {
        $command = Get-Command $commandName -ErrorAction SilentlyContinue
        if ($null -eq $command) {
            continue
        }
        if ($commandName -like 'py*') {
            foreach ($selector in @('-3.14', '-3')) {
                $pythonPath = Test-PythonExecutable -Executable $command.Source -PrefixArguments @($selector)
                if ($pythonPath) {
                    return $pythonPath
                }
            }
        } else {
            $pythonPath = Test-PythonExecutable -Executable $command.Source
            if ($pythonPath) {
                return $pythonPath
            }
        }
    }
    return $null
}

function Invoke-CleanUvCommand {
    param(
        [string]$UvPath,
        [string[]]$Arguments,
        [switch]$Capture
    )
    $saved = @{}
    $scrubbedNames = @(
        'UV_FIND_LINKS',
        'UV_NO_INDEX',
        'UV_NO_SOURCES',
        'UV_CONFIG_FILE'
    )
    foreach ($name in @([Environment]::GetEnvironmentVariables('Process').Keys)) {
        if ($name -notlike 'UV_*') {
            continue
        }
        $upperName = $name.ToUpperInvariant()
        if ($upperName -notlike '*INDEX*' -and $upperName -notin $scrubbedNames) {
            continue
        }
        $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $previousErrorActionPreference = $ErrorActionPreference
    try {
        # Native tools may write progress or warnings to stderr. Capture those
        # lines instead of letting Windows PowerShell 5.1 turn them into
        # terminating errors; callers inspect $script:LastCommandExitCode.
        $ErrorActionPreference = 'Continue'
        $script:LastCommandExitCode = 1
        if ($Capture) {
            $output = & $UvPath @Arguments 2>&1
            $script:LastCommandExitCode = $LASTEXITCODE
            return $output
        }
        & $UvPath @Arguments
        $script:LastCommandExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        foreach ($name in $saved.Keys) {
            [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
        }
    }
}

function Find-UvCommand {
    $command = Get-Command 'uv.exe' -ErrorAction SilentlyContinue
    if ($null -ne $command -and $command.Source) {
        return $command.Source
    }
    $userProfile = $env:USERPROFILE
    if ([string]::IsNullOrWhiteSpace($userProfile)) {
        $userProfile = [Environment]::GetFolderPath('UserProfile')
    }
    if (-not [string]::IsNullOrWhiteSpace($userProfile)) {
        $localUv = Join-Path (Join-Path $userProfile '.local\bin') 'uv.exe'
        if (Test-Path -LiteralPath $localUv -PathType Leaf) {
            return $localUv
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($env:CARGO_HOME)) {
        $cargoUv = Join-Path (Join-Path $env:CARGO_HOME 'bin') 'uv.exe'
        if (Test-Path -LiteralPath $cargoUv -PathType Leaf) {
            return $cargoUv
        }
    }
    return $null
}

function Convert-WebResponseText {
    param($Content)
    if ($Content -is [byte[]]) {
        return [System.Text.Encoding]::UTF8.GetString($Content)
    }
    if ($null -eq $Content) {
        return ''
    }
    return [string]::Join('', @($Content | ForEach-Object { [string]$_ }))
}

function Get-Sha256Hex {
    param([string]$FilePath)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($FilePath)
        try {
            $hashBytes = $sha.ComputeHash($stream)
            return (($hashBytes | ForEach-Object { $_.ToString('x2') }) -join '')
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
}

function Assert-FileSha256 {
    param(
        [string]$FilePath,
        [string]$ExpectedSha256
    )
    if ([string]::IsNullOrWhiteSpace($ExpectedSha256)) {
        throw 'Published SHA-256 checksum is empty; refusing to continue.'
    }
    $expected = ($ExpectedSha256.Trim() -split '\s+')[0].ToLowerInvariant()
    if ($expected -notmatch '^[0-9a-f]{64}$') {
        throw 'Published SHA-256 checksum is invalid; refusing to continue.'
    }
    $actual = (Get-Sha256Hex -FilePath $FilePath).ToLowerInvariant()
    if ($actual -ne $expected) {
        throw "SHA-256 checksum mismatch for downloaded artifact. Expected $expected, got $actual. Installation aborted."
    }
}

function Install-Uv {
    param(
        [string]$Architecture,
        [string]$RequestedUvVersion = $script:DefaultUvVersion
    )
    if ($RequestedUvVersion -notmatch '^[0-9][0-9A-Za-z.+-]{0,40}$') {
        throw "Invalid uv version '$RequestedUvVersion'."
    }
    $assetName = Get-UvReleaseAssetName -Architecture $Architecture
    $releaseBase = "$($script:UvReleaseBaseUrl)/$RequestedUvVersion"
    $assetUrl = "$releaseBase/$assetName"
    $checksumUrl = "$assetUrl.sha256"
    $tempDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ("hashcode-uv-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDirectory -Force | Out-Null
    try {
        $archivePath = Join-Path $tempDirectory $assetName
        Write-Host "Downloading uv $RequestedUvVersion from official GitHub releases..."
        Invoke-WebRequest -Uri $assetUrl -OutFile $archivePath -UseBasicParsing
        $checksumResponse = Invoke-WebRequest -Uri $checksumUrl -UseBasicParsing
        $expectedChecksum = Convert-WebResponseText -Content $checksumResponse.Content
        Assert-FileSha256 -FilePath $archivePath -ExpectedSha256 $expectedChecksum

        $extractDirectory = Join-Path $tempDirectory 'extract'
        Expand-Archive -LiteralPath $archivePath -DestinationPath $extractDirectory -Force
        $uvBinary = Get-ChildItem -LiteralPath $extractDirectory -Filter 'uv.exe' -Recurse -File |
            Select-Object -First 1
        if ($null -eq $uvBinary) {
            throw 'uv.exe was not found in the verified uv archive.'
        }
        $userProfile = $env:USERPROFILE
        if ([string]::IsNullOrWhiteSpace($userProfile)) {
            $userProfile = [Environment]::GetFolderPath('UserProfile')
        }
        $installDirectory = if (-not [string]::IsNullOrWhiteSpace($env:UV_INSTALL_DIR)) {
            $env:UV_INSTALL_DIR
        } else {
            Join-Path $userProfile '.local\bin'
        }
        New-Item -ItemType Directory -Path $installDirectory -Force | Out-Null
        $targetUv = Join-Path $installDirectory 'uv.exe'
        Copy-Item -LiteralPath $uvBinary.FullName -Destination $targetUv -Force
        $uvxBinary = Get-ChildItem -LiteralPath $extractDirectory -Filter 'uvx.exe' -Recurse -File |
            Select-Object -First 1
        if ($null -ne $uvxBinary) {
            Copy-Item -LiteralPath $uvxBinary.FullName -Destination (Join-Path $installDirectory 'uvx.exe') -Force
        }
        return $targetUv
    } finally {
        Remove-Item -LiteralPath $tempDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Install-HashCodeTool {
    param(
        [string]$UvPath,
        [string]$PythonPath,
        [string]$RequestedVersion
    )
    $package = $script:HashCodePackageName
    if (-not [string]::IsNullOrWhiteSpace($RequestedVersion)) {
        $normalized = $RequestedVersion.Trim()
        if ($normalized.StartsWith('v') -or $normalized.StartsWith('V')) {
            $normalized = $normalized.Substring(1)
        }
        if ($normalized -notmatch '^[0-9][0-9A-Za-z.+-]{0,63}$') {
            throw "Invalid HashCode version '$RequestedVersion'."
        }
        $package = "$($script:HashCodePackageName)==$normalized"
    }
    $uvArguments = @(
        'tool', 'install', '--force', '--no-config'
    )
    if ([string]::IsNullOrWhiteSpace($RequestedVersion)) {
        $uvArguments += '--upgrade'
    }
    $uvArguments += @(
        '--python', $PythonPath,
        '--default-index', $script:OfficialPyPiIndex,
        $package
    )
    Write-Host "Installing HashCode from the official PyPI index..."
    Invoke-CleanUvCommand -UvPath $UvPath -Arguments $uvArguments
    if ($script:LastCommandExitCode -ne 0) {
        throw "HashCode installation failed (uv exit code $($script:LastCommandExitCode))."
    }
    return $package
}

function Get-UvToolBinDirectory {
    param([string]$UvPath)
    try {
        $output = Invoke-CleanUvCommand -UvPath $UvPath -Arguments @('tool', 'dir', '--bin') -Capture
        if ($script:LastCommandExitCode -eq 0 -and $null -ne $output) {
            $line = @($output | ForEach-Object { $_.ToString().Trim() } | Where-Object { $_ }) |
                Select-Object -First 1
            if ($line) {
                return [System.IO.Path]::GetFullPath($line)
            }
        }
    } catch {
        # Fall through to uv's default user tool bin location.
    }
    $userProfile = $env:USERPROFILE
    if ([string]::IsNullOrWhiteSpace($userProfile)) {
        $userProfile = [Environment]::GetFolderPath('UserProfile')
    }
    return [System.IO.Path]::GetFullPath((Join-Path $userProfile '.local\bin'))
}

function Get-UserRegistryPathEntry {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $false)
    if ($null -eq $key) {
        return [pscustomobject]@{
            RawPath = ''
            ValueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        }
    }
    try {
        $rawPath = ''
        $valueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        try {
            $rawPath = [string]$key.GetValue(
                'Path',
                '',
                [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames
            )
            $valueKind = $key.GetValueKind('Path')
        } catch [System.IO.IOException] {
            $rawPath = ''
        } catch [System.ArgumentException] {
            $rawPath = ''
        }
        return [pscustomobject]@{
            RawPath = $rawPath
            ValueKind = $valueKind
        }
    } finally {
        $key.Close()
    }
}

function Set-UserRegistryPathEntry {
    param(
        [string]$Value,
        [Microsoft.Win32.RegistryValueKind]$ValueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString
    )
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    if ($null -eq $key) {
        $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    }
    try {
        $key.SetValue('Path', $Value, $ValueKind)
    } finally {
        $key.Close()
    }
}

function Add-UserPathEntry {
    param([string]$Directory)
    $changed = $false
    $processPath = [Environment]::GetEnvironmentVariable('Path', 'Process')
    if (-not (Test-PathListContains -PathValue $processPath -Entry $Directory)) {
        [Environment]::SetEnvironmentVariable(
            'Path',
            (Merge-PathEntry -PathValue $processPath -Entry $Directory),
            'Process'
        )
        $changed = $true
    }

    $current = Get-UserRegistryPathEntry
    if (-not (Test-PathListContains -PathValue $current.RawPath -Entry $Directory)) {
        $newUserPath = Merge-PathEntry -PathValue $current.RawPath -Entry $Directory
        Set-UserRegistryPathEntry -Value $newUserPath -ValueKind $current.ValueKind
        $changed = $true
    }
    return $changed
}

function Invoke-HashCodeInstall {
    param(
        [string]$RequestedVersion = $Version,
        [string]$RequestedUvVersion = $UvVersion,
        [switch]$SkipUserPathUpdate = $SkipPathUpdate
    )
    $previousProgressPreference = $ProgressPreference
    $ProgressPreference = 'SilentlyContinue'
    try {
        Assert-IsWindows
        $architecture = Get-WindowsArchitecture
        if ($architecture -notin @('x64', 'arm64')) {
            throw "Unsupported Windows architecture. HashCode supports x64 and ARM64 only."
        }

        $pythonPath = Find-CompatiblePython
        if ([string]::IsNullOrWhiteSpace($pythonPath)) {
            throw 'Python 3.14 or newer was not found. Install Python 3.14 for Windows from https://www.python.org/downloads/windows/ (check "Add python.exe to PATH") and run the installer again.'
        }

        $uvPath = Find-UvCommand
        if ([string]::IsNullOrWhiteSpace($uvPath)) {
            $uvPath = Install-Uv -Architecture $architecture -RequestedUvVersion $RequestedUvVersion
        } else {
            Write-Host "Using existing uv at $uvPath"
        }
        try {
            Invoke-CleanUvCommand -UvPath $uvPath -Arguments @('--version')
            if ($script:LastCommandExitCode -ne 0) {
                throw "uv at '$uvPath' could not be executed."
            }
        } catch {
            throw "uv at '$uvPath' could not be executed: $($_.Exception.Message)"
        }

        Install-HashCodeTool -UvPath $uvPath -PythonPath $pythonPath -RequestedVersion $RequestedVersion | Out-Null
        $binDirectory = Get-UvToolBinDirectory -UvPath $uvPath
        if ([string]::IsNullOrWhiteSpace($binDirectory)) {
            throw 'Could not determine the uv tool executable directory.'
        }
        if (-not $SkipUserPathUpdate) {
            $pathChanged = Add-UserPathEntry -Directory $binDirectory
            $env:Path = Merge-PathEntry -PathValue $env:Path -Entry $binDirectory
            if ($pathChanged) {
                Write-Host "Added $binDirectory to the user PATH. Open a new terminal to use it from other windows."
            } else {
                Write-Host "Tool directory is already on PATH: $binDirectory"
            }
        }

        $hashcodeExe = Join-Path $binDirectory 'hashcode.exe'
        if (-not (Test-Path -LiteralPath $hashcodeExe -PathType Leaf)) {
            throw "HashCode executable was not found at $hashcodeExe after installation."
        }
        Push-Location $env:TEMP
        try {
            $previousErrorActionPreference = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            try {
                $versionOutput = @(& $hashcodeExe --version 2>&1)
                $versionExit = $LASTEXITCODE
                if ($versionExit -ne 0) {
                    throw "Installed HashCode failed --version verification (exit code $versionExit)."
                }
                $helpOutput = @(& $hashcodeExe --help 2>&1)
                $helpExit = $LASTEXITCODE
                if ($helpExit -ne 0) {
                    throw "Installed HashCode failed --help verification (exit code $helpExit)."
                }
            } finally {
                $ErrorActionPreference = $previousErrorActionPreference
            }
        } finally {
            Pop-Location
        }

        $verifiedLines = @($versionOutput | ForEach-Object { $_.ToString().Trim() } | Where-Object { $_ })
        $verifiedVersion = $verifiedLines | Select-Object -First 1
        if ([string]::IsNullOrWhiteSpace($verifiedVersion) -or $verifiedVersion -notmatch '^hashcode\s+\S+') {
            throw "Installed HashCode returned an unexpected version string: '$verifiedVersion'."
        }
        $helpText = [string]::Join("`n", @($helpOutput | ForEach-Object { $_.ToString() }))
        foreach ($expectedCommand in @('setup', 'update', 'uninstall')) {
            if ($helpText -notmatch ("(?im)^\s*" + [regex]::Escape($expectedCommand) + '\b')) {
                throw "Installed HashCode help output is missing the '$expectedCommand' command."
            }
        }
        Write-Host ''
        Write-Host "HashCode installed successfully: $verifiedVersion" -ForegroundColor Green
        Write-Host "Executable: $hashcodeExe"
        Write-Host ''
        Write-Host 'Next steps:'
        Write-Host '  1. Open a new terminal (or use the current one) so PATH is refreshed.'
        Write-Host '  2. Run: hashcode setup'
        Write-Host '  3. Change to a project directory and run: hashcode'
        Write-Host ''
        Write-Host 'Useful commands: hashcode --version | hashcode --help | hashcode update | hashcode uninstall'
        return 0
    } finally {
        $ProgressPreference = $previousProgressPreference
    }
}

if (-not $env:HASHCODE_INSTALLER_LIBRARY) {
    $installerFailure = $null
    try {
        Invoke-HashCodeInstall | Out-Null
    } catch {
        $installerFailure = $_.Exception.Message
    }
    if ($PSCommandPath) {
        # Invoked as a script file (for example: powershell -File install.ps1):
        # report the failure and return a non-zero process exit code.
        if ($null -ne $installerFailure) {
            Write-Host ''
            Write-Host ("HashCode installation failed: " + $installerFailure) -ForegroundColor Red
            exit 1
        }
        exit 0
    }
    # Invoked through `irm ... | iex` inside the user's PowerShell session.
    # Do not call `exit` here: that would close the user's terminal window.
    if ($null -ne $installerFailure) {
        throw ("HashCode installation failed: " + $installerFailure)
    }
}
