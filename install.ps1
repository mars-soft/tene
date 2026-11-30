param(
    [string]$Prefix = (Join-Path $env:LOCALAPPDATA "tene"),
    [switch]$Service
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ShareDir = Join-Path $Prefix "share"
$BinDir = Join-Path $Prefix "bin"

function Resolve-RealPython([string]$Name) {
    $Found = Get-Command $Name -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -and $_.Source -notlike "*\WindowsApps\*" } |
        Select-Object -First 1
    if ($Found) { return $Found.Source }
    return $null
}

$PyCmd = Resolve-RealPython "python"
if (-not $PyCmd) { $PyCmd = Resolve-RealPython "py" }
if (-not $PyCmd) { throw "Python 3.10+ not found on PATH (excluding Microsoft Store aliases)." }

New-Item -ItemType Directory -Force -Path $ShareDir, $BinDir | Out-Null
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $ShareDir "tene"), (Join-Path $ShareDir "bin")
Copy-Item -Recurse -Force (Join-Path $ScriptDir "tene") (Join-Path $ShareDir "tene")
Copy-Item -Recurse -Force (Join-Path $ScriptDir "bin") (Join-Path $ShareDir "bin")
$BuildCommit = $env:TENE_BUILD_COMMIT
if (-not $BuildCommit) {
    try {
        $BuildCommit = (& git -C $ScriptDir rev-parse --short HEAD 2>$null).Trim()
    } catch {}
}
if ($BuildCommit) {
    Set-Content -Encoding ASCII -Path (Join-Path $ShareDir "tene\BUILD_COMMIT") -Value $BuildCommit
}

$Entry = Join-Path $ShareDir "bin\tene"
$CmdWrapper = Join-Path $BinDir "tene.cmd"
"@echo off`r`n`"$PyCmd`" `"$Entry`" %*`r`n" | Set-Content -Encoding ASCII -Path $CmdWrapper

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath) { $UserPath = "" }
if ($UserPath.Split(";") -notcontains $BinDir) {
    $NewPath = if ($UserPath) { "$UserPath;$BinDir" } else { $BinDir }
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
}

if ($Service) {
    $PyW = Resolve-RealPython "pythonw"
    if (-not $PyW) { $PyW = Resolve-RealPython "pyw" }
    if (-not $PyW) { $PyW = $PyCmd }
    $StartupDir = [Environment]::GetFolderPath("Startup")
    $VbsPath = Join-Path $StartupDir "Tene.vbs"
    $EscPyW = $PyW.Replace('"', '""')
    $EscEntry = $Entry.Replace('"', '""')
    $Vbs = "CreateObject(`"WScript.Shell`").Run `"`"`"$EscPyW`"`" `"`"$EscEntry`"`"`", 0, False"
    Set-Content -Encoding ASCII -Path $VbsPath -Value $Vbs
    Start-Process -FilePath $PyW -ArgumentList "`"$Entry`"" -WindowStyle Hidden
}

Write-Output "installed $CmdWrapper"
