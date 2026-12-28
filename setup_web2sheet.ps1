# User-level Windows bootstrap. No admin requirement or computer-wide changes.
# Python from python.org via the official WinGet package is installed ONLY after consent.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Find-Web2SheetPython {
    $probe = 'import sys, tkinter; assert sys.version_info >= (3,10); print(sys.executable)'
    $localRoot = Join-Path $env:LOCALAPPDATA 'Programs\Python'
    $candidates = @()
    if (Test-Path $localRoot) {
        $candidates += @(Get-ChildItem $localRoot -Directory -ErrorAction SilentlyContinue |
          Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'python.exe' })
    }
    $existingVenv = Join-Path $env:LOCALAPPDATA 'Web2Sheet Studio\.venv\Scripts\python.exe'
    $candidates = @($existingVenv) + $candidates
    foreach ($p in $candidates) {
        if (Test-Path -LiteralPath $p) {
            try {
                $resolved = & $p -c $probe 2>$null
                if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath "$resolved")) { return "$resolved" }
            } catch {}
        }
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $resolved = & $launcher.Source -3 -c $probe 2>$null
            if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath "$resolved")) { return "$resolved" }
        } catch {}
    }
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command -and $command.Source -notlike '*\WindowsApps\*') {
        try {
            $resolved = & $command.Source -c $probe 2>$null
            if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath "$resolved")) { return "$resolved" }
        } catch {}
    }
    return $null
}
try {
    $python = Find-Web2SheetPython
    if (-not $python) {
        Write-Host 'A supported Python 3.10+ installation with Tkinter was not found.'
        $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
        if (-not $winget) {
            Write-Host 'Install Python 3.12 from https://www.python.org/downloads/windows/ with Tkinter, then run this setup again.'
            exit 1
        }
        $consent = Read-Host 'Install official Python 3.12 for your Windows user using WinGet? This downloads software and accepts its package/source terms. Type YES to continue'
        if ($consent -ne 'YES') { Write-Host 'Installation cancelled. No Python was installed.'; exit 1 }
        & $winget.Source install --id Python.Python.3.12 --exact --scope user --source winget --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -ne 0) { throw 'WinGet could not install Python. Install it from python.org and retry.' }
        $python = Find-Web2SheetPython
        if (-not $python) { throw 'Python installation is not yet visible. Close setup and open it again.' }
    }
    Write-Host 'Starting Web2Sheet installation. First use may download free Python packages.'
    & $python (Join-Path $PSScriptRoot 'install_studio.py')
    exit $LASTEXITCODE
} catch {
    Write-Host ("Setup stopped: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
