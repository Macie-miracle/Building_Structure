# Installs Building Structure for the current Windows user and creates a Desktop icon.
# Run from the repository folder:   powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

# 1. Find Python 3.10+ (py launcher first, then python on PATH)
$py = $null
foreach ($cand in @("py -3", "python")) {
    try {
        $v = & cmd /c "$cand -c `"import sys;print(sys.version_info>=(3,10))`"" 2>$null
        if ($v -eq "True") { $py = $cand; break }
    } catch {}
}
if (-not $py) {
    Write-Host "Python 3.10+ not found. Installing Python 3.12 with winget..."
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $py = "py -3"
}

# 2. Install the package for this user (editable, so updating the folder updates the app)
& cmd /c "$py -m pip install --user --upgrade pip" | Out-Null
& cmd /c "$py -m pip install --user -e `"$repo`""
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# 3. Locate pythonw.exe (runs the app without a console window)
$exe = (& cmd /c "$py -c `"import sys;print(sys.executable)`"").Trim()
$pyw = Join-Path (Split-Path $exe) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $exe }

# 4. Desktop shortcut with the app icon
$icon = Join-Path $repo "rcstruct\gui\static\icon.ico"
$desktop = [Environment]::GetFolderPath("Desktop")
$lnk = Join-Path $desktop "Building Structure.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = $pyw
$s.Arguments = "-m rcstruct.gui"
$s.WorkingDirectory = $repo
$s.IconLocation = "$icon,0"
$s.Description = "Building Structure - RC structural design"
$s.Save()
Write-Host "Created $lnk"
