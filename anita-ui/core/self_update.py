"""Pure script template builders for the detached Windows self-updater."""


def build_updater_ps1_script() -> str:
    """Returns the PowerShell 5.1 self-updater script body (configured via env vars)."""
    return r"""$ErrorActionPreference = 'Continue'
$installer     = $env:ANITA_INSTALLER_PATH
$currentExe    = $env:ANITA_CURRENT_EXE
$installDir    = $env:ANITA_INSTALL_DIR
$parentPidRaw  = $env:ANITA_PARENT_PID
$targetVersion = $env:ANITA_TARGET_VERSION
$tmpDir        = $env:ANITA_TMP_DIR
$logFile       = $env:ANITA_LOG_FILE
$innoLog       = $env:ANITA_INNO_LOG
$targetProcs   = @('AnitaVPN', 'xray', 'sing-box', 'PattN', 'aether', 'mihomo')

function Write-Log {
    param([string]$Message)
    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $line = "[$ts] $Message"
    Write-Host $line
    if ($logFile) {
        try {
            Add-Content -Path $logFile -Value $line -Encoding UTF8 -ErrorAction SilentlyContinue
        } catch {}
    }
}

function Stop-TargetProcesses {
    foreach ($name in $targetProcs) {
        try {
            $procs = Get-Process -Name $name -ErrorAction SilentlyContinue
            if ($procs) {
                $procs | Stop-Process -Force -ErrorAction SilentlyContinue
            }
        } catch {}
        try {
            & taskkill.exe /F /IM "$name.exe" *> $null
        } catch {}
    }
}

Clear-Host
Write-Host "================================================================" -ForegroundColor Yellow
Write-Host "                     ANITA VPN AUTO-UPDATER                     " -ForegroundColor Yellow
if ($targetVersion) {
    Write-Host ("                     Target Version: " + $targetVersion) -ForegroundColor Cyan
}
Write-Host "================================================================" -ForegroundColor Yellow
Write-Host "  Applying update safely. Please wait; Anita VPN will restart." -ForegroundColor Gray
Write-Host "================================================================" -ForegroundColor Yellow
Write-Host ""

Write-Log "=== Anita VPN Auto-Updater started (target=$targetVersion, pid=$PID) ==="
Write-Log "Installer: $installer"
Write-Log "CurrentExe: $currentExe"
Write-Log "InstallDir: $installDir"

if (-not $installer -or -not (Test-Path -LiteralPath $installer)) {
    Write-Host ""
    Write-Host "ERROR: Installer file not found: $installer" -ForegroundColor Red
    Write-Log "ERROR: Installer file not found: $installer"
    Start-Sleep -Seconds 8
    exit 1
}

# 1. Wait up to 8s for parent PID to exit; force-stop if still alive after 3s.
if ($parentPidRaw -match '^\d+$') {
    $parentPid = [int]$parentPidRaw
    $waitStart = Get-Date
    while (((Get-Date) - $waitStart).TotalSeconds -lt 8) {
        $p = Get-Process -Id $parentPid -ErrorAction SilentlyContinue
        if (-not $p) { break }
        if (((Get-Date) - $waitStart).TotalSeconds -ge 3) {
            Write-Log "Parent process (PID $parentPid) still alive after 3s; forcing stop..."
            try { Stop-Process -Id $parentPid -Force -ErrorAction SilentlyContinue } catch {}
        }
        Start-Sleep -Milliseconds 300
    }
}

# 2. Force-stop all Anita VPN & engine processes (including tray instances).
Write-Log "Stopping running Anita VPN and engine processes..."
Stop-TargetProcesses

# 3. Reset Windows system proxy.
try {
    $proxyReg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
    Set-ItemProperty -Path $proxyReg -Name 'ProxyEnable' -Value 0 -Type DWord -ErrorAction SilentlyContinue
    Write-Log "Windows system proxy reset (ProxyEnable=0)."
} catch {
    Write-Log "Warning: Could not reset system proxy: $($_.Exception.Message)"
}

# 4. Wait-for-unlock loop (up to 15s, poll every 500ms).
$unlockDeadline = (Get-Date).AddSeconds(15)
$isUnlocked = $false
while ((Get-Date) -lt $unlockDeadline) {
    $running = @()
    foreach ($name in $targetProcs) {
        if (Get-Process -Name $name -ErrorAction SilentlyContinue) {
            $running += $name
        }
    }
    if ($running.Count -gt 0) {
        Write-Log ("Waiting for processes to exit: " + ($running -join ', '))
        Stop-TargetProcesses
        Start-Sleep -Milliseconds 500
        continue
    }

    $fileLocked = $false
    if ($currentExe -and (Test-Path -LiteralPath $currentExe)) {
        $fs = $null
        try {
            $fs = [System.IO.File]::Open($currentExe, 'Open', 'ReadWrite', 'None')
        } catch [System.UnauthorizedAccessException] {
            $fs = $null
            # Non-elevated process cannot open ReadWrite under Program Files; probe Read-exclusive instead.
            try {
                $fs = [System.IO.File]::Open($currentExe, 'Open', 'Read', 'None')
            } catch [System.UnauthorizedAccessException] {
                $fileLocked = $false
            } catch {
                $fileLocked = $true
            }
        } catch {
            $fileLocked = $true
        } finally {
            if ($null -ne $fs) {
                $fs.Close()
                $fs.Dispose()
            }
        }
    }

    if (-not $fileLocked) {
        $isUnlocked = $true
        break
    }

    Write-Log "Waiting for file lock release on $currentExe..."
    Start-Sleep -Milliseconds 500
}
if (-not $isUnlocked) {
    Write-Log "Warning: Unlock wait timed out after 15s; continuing to installer."
} else {
    Write-Log "All target processes stopped and files unlocked."
}

# 5. Build Inno Setup arguments (quote paths containing spaces).
$innoArgs = @(
    '/VERYSILENT',
    '/SUPPRESSMSGBOXES',
    '/NORESTART',
    '/SP-',
    '/CLOSEAPPLICATIONS',
    '/FORCECLOSEAPPLICATIONS',
    ('/LOG="' + $innoLog + '"')
)
if ($installDir -and $installDir.Trim().Length -gt 0) {
    $cleanDir = $installDir.Trim().TrimEnd('\', '/')
    $innoArgs += ('/DIR="' + $cleanDir + '"')
}

# 6. Check elevation status.
$isElevated = $false
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    $isElevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} catch {}
Write-Log "Running elevated: $isElevated"

function Invoke-AnitaInstaller {
    $code = -1
    try {
        if ($isElevated) {
            $proc = Start-Process -FilePath $installer -ArgumentList $innoArgs -Wait -PassThru -ErrorAction Stop
        } else {
            $proc = Start-Process -FilePath $installer -ArgumentList $innoArgs -Verb RunAs -Wait -PassThru -ErrorAction Stop
        }
        if ($null -ne $proc) {
            $code = $proc.ExitCode
        }
    } catch {
        Write-Log "Installer invocation failed: $($_.Exception.Message)"
        $code = -1
    }

    # Safety loop (up to 15s) ensuring AnitaVPN_Update_Setup has fully exited.
    $setupDeadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $setupDeadline) {
        if (-not (Get-Process -Name 'AnitaVPN_Update_Setup' -ErrorAction SilentlyContinue)) {
            break
        }
        Write-Log "Waiting for AnitaVPN_Update_Setup process to finish..."
        Start-Sleep -Milliseconds 500
    }

    return $code
}

# 7. Run installer synchronously; retry once on non-zero exit code.
Write-Log "Launching Inno Setup installer..."
$exitCode = Invoke-AnitaInstaller
Write-Log "Installer exit code (attempt 1): $exitCode"

if ($exitCode -ne 0) {
    Write-Log "Installer failed with exit code $exitCode. Killing lingering processes and retrying once..."
    Stop-TargetProcesses
    Start-Sleep -Seconds 2
    $exitCode = Invoke-AnitaInstaller
    Write-Log "Installer exit code (attempt 2): $exitCode"
}

if ($exitCode -ne 0) {
    Write-Host ""
    Write-Host "================================================================" -ForegroundColor Red
    Write-Host ("  ERROR: Update failed (exit code: " + $exitCode + ").") -ForegroundColor Red
    Write-Host ("  Update log: " + $logFile) -ForegroundColor Yellow
    Write-Host ("  Inno log:   " + $innoLog) -ForegroundColor Yellow
    Write-Host "================================================================" -ForegroundColor Red
    Write-Log "ERROR: Update failed after retry (exit code=$exitCode)."
    Start-Sleep -Seconds 8
    exit $exitCode
}

# 8. Resolve updated AnitaVPN.exe location.
$launchExe = ''
if ($currentExe -and (Test-Path -LiteralPath $currentExe)) {
    $launchExe = $currentExe
} elseif (Test-Path -LiteralPath 'C:\Program Files\AnitaVPN\AnitaVPN.exe') {
    $launchExe = 'C:\Program Files\AnitaVPN\AnitaVPN.exe'
} else {
    $regKeys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}_is1',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}_is1',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}_is1'
    )
    foreach ($rk in $regKeys) {
        try {
            $loc = (Get-ItemProperty -Path $rk -Name 'InstallLocation' -ErrorAction SilentlyContinue).InstallLocation
            if ($loc) {
                $candidate = Join-Path $loc 'AnitaVPN.exe'
                if (Test-Path -LiteralPath $candidate) {
                    $launchExe = $candidate
                    break
                }
            }
        } catch {}
    }
}

# 9. Flush filesystem and relaunch updated Anita VPN.
Start-Sleep -Seconds 1
if ($launchExe) {
    Write-Log "Relaunching Anita VPN: $launchExe"
    try {
        $workDir = Split-Path -Path $launchExe -Parent
        Start-Process -FilePath $launchExe -WorkingDirectory $workDir
    } catch {
        Write-Log "ERROR: Failed to launch $launchExe : $($_.Exception.Message)"
    }

    $confirmDeadline = (Get-Date).AddSeconds(6)
    $started = $false
    while ((Get-Date) -lt $confirmDeadline) {
        if (Get-Process -Name 'AnitaVPN' -ErrorAction SilentlyContinue) {
            $started = $true
            break
        }
        Start-Sleep -Milliseconds 400
    }
    if ($started) {
        Write-Log "Confirmed AnitaVPN is running."
    } else {
        Write-Log "Warning: AnitaVPN process not detected within 6s of launch."
    }
} else {
    Write-Log "ERROR: Could not locate installed AnitaVPN.exe to relaunch."
    Start-Sleep -Seconds 5
}

# 10. Schedule detached temp directory cleanup ONLY after everything above completes.
if ($tmpDir -and (Test-Path -LiteralPath $tmpDir)) {
    $cleanCmd = 'ping 127.0.0.1 -n 5 >nul & rmdir /s /q "' + $tmpDir + '"'
    try {
        Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', $cleanCmd -WindowStyle Hidden
        Write-Log "Scheduled temp cleanup for $tmpDir."
    } catch {
        Write-Log "Warning: Failed to schedule temp cleanup: $($_.Exception.Message)"
    }
}

Write-Log "=== Anita VPN Auto-Updater finished successfully ==="
exit 0
"""


def build_updater_cmd_script() -> str:
    """Returns the CMD launcher/fallback wrapper script body (configured via env vars)."""
    return r"""@echo off
chcp 65001 >nul
title Anita VPN Auto-Updater
where powershell.exe >nul 2>&1
if errorlevel 1 goto fallback
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ANITA_UPDATER_PS1%"
exit /b %ERRORLEVEL%

:fallback
echo ================================================================
echo                      ANITA VPN AUTO-UPDATER
echo ================================================================
echo  PowerShell unavailable; running fallback installer...
echo ================================================================
ping 127.0.0.1 -n 5 >nul
for %%P in (AnitaVPN.exe xray.exe sing-box.exe PattN.exe aether.exe mihomo.exe) do (
    taskkill /F /IM %%P >nul 2>&1
)
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyEnable /t REG_DWORD /d 0 /f >nul 2>&1
ping 127.0.0.1 -n 3 >nul
if defined ANITA_INSTALL_DIR (
    start "" /wait "%ANITA_INSTALLER_PATH%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /LOG="%ANITA_INNO_LOG%" /DIR="%ANITA_INSTALL_DIR%"
) else (
    start "" /wait "%ANITA_INSTALLER_PATH%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /LOG="%ANITA_INNO_LOG%"
)
set "UPD_ERR=%ERRORLEVEL%"
if not "%UPD_ERR%"=="0" (
    echo Update installer exited with error code %UPD_ERR%.
    echo Inno log: %ANITA_INNO_LOG%
    ping 127.0.0.1 -n 9 >nul
    exit /b %UPD_ERR%
)
ping 127.0.0.1 -n 2 >nul
if exist "%ANITA_CURRENT_EXE%" (
    start "" "%ANITA_CURRENT_EXE%"
) else if exist "C:\Program Files\AnitaVPN\AnitaVPN.exe" (
    start "" "C:\Program Files\AnitaVPN\AnitaVPN.exe"
)
if defined ANITA_TMP_DIR (
    start "" /min cmd.exe /c "ping 127.0.0.1 -n 5 >nul & rmdir /s /q "%ANITA_TMP_DIR%""
)
exit /b 0
"""
