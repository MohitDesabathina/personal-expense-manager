param([switch]$Offline)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# pwsh and IDE hosts can pass a PSModulePath that omits Windows PowerShell.
Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Utility/Microsoft.PowerShell.Utility.psd1')

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$runtimeRoot = Join-Path $root '.tools\python-3.14'
$target = Join-Path $runtimeRoot 'windows-x64'
$python = Join-Path $target 'python\python.exe'
$manifest = (Get-Content (Join-Path $root 'runtime.windows-x64.manifest') | Where-Object { $_ }).Split('|')
$archiveName = $manifest[0]
$archiveUrl = $manifest[1]
$archiveHash = $manifest[2]
$archiveDir = Join-Path $root '.tools\cache\runtime'
$archive = Join-Path $archiveDir $archiveName
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
New-Item -ItemType Directory -Force -Path $archiveDir, $runtimeRoot, (Join-Path $root '.runtime') | Out-Null

if (-not (Test-Path $python)) {
    if (-not (Test-Path $archive)) {
        if ($Offline) { throw "Missing runtime artifact: $archiveName" }
        Invoke-WebRequest -Uri $archiveUrl -OutFile $archive
    }
    $actualHash = (Get-FileHash -Algorithm SHA256 $archive).Hash.ToLowerInvariant()
    if ($actualHash -ne $archiveHash) { throw "Bad SHA-256 for $archiveName" }
    $names = & $tar -tzf $archive
    if ($LASTEXITCODE -ne 0) { throw "Cannot list $archiveName" }
    $verbose = & $tar -tvzf $archive
    foreach ($line in $verbose) {
        if ($line -notmatch '^[-d]') { throw "Unsafe archive member type: $line" }
    }
    foreach ($name in $names) {
        $normal = $name.Replace('\', '/')
        if ($normal.StartsWith('/') -or $normal -match '^[A-Za-z]:' -or ($normal.Split('/') -contains '..')) {
            throw "Unsafe archive member: $name"
        }
    }
    $staging = Join-Path $runtimeRoot '.staging-windows-x64'
    try {
        if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
        New-Item -ItemType Directory -Path $staging | Out-Null
        & $tar -xzf $archive -C $staging
        if ($LASTEXITCODE -ne 0) { throw "Cannot extract $archiveName" }
        $stagedPython = Join-Path $staging 'python\python.exe'
        $probe = & $stagedPython (Join-Path $root 'scripts\probe.py')
        if ($LASTEXITCODE -ne 0) { throw 'Extracted CPython/Tcl/Tk/SQLite probe failed' }
        Move-Item $staging $target
        $probe | Set-Content -Encoding UTF8 (Join-Path $target 'probe.json')
    } catch {
        if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
        throw
    }
} else {
    $probe = & $python (Join-Path $root 'scripts\probe.py')
    if ($LASTEXITCODE -ne 0) { throw 'Installed CPython/Tcl/Tk/SQLite probe failed' }
    $probe | Set-Content -Encoding UTF8 (Join-Path $target 'probe.json')
}

$wheelDir = Join-Path $root '.tools\cache\wheels\windows-x64'
New-Item -ItemType Directory -Force -Path $wheelDir | Out-Null
$lock = Join-Path $root 'requirements.windows-x64.lock'
foreach ($line in Get-Content $lock) {
    if (-not $line.StartsWith('# artifact|')) { continue }
    $parts = $line.Substring(2).Split('|')
    $wheel = Join-Path $wheelDir $parts[1]
    if (-not (Test-Path $wheel)) {
        if ($Offline) { throw "Missing wheel artifact: $($parts[1])" }
        Invoke-WebRequest -Uri $parts[2] -OutFile $wheel
    }
    $wheelHash = (Get-FileHash -Algorithm SHA256 $wheel).Hash.ToLowerInvariant()
    if ($wheelHash -ne $parts[3]) { throw "Bad SHA-256 for $($parts[1])" }
}

$venv = Join-Path $root '.venv'
if (!(Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv' }
}
$venvPython = Join-Path $venv 'Scripts\python.exe'
& $venvPython -m pip install --no-index --find-links $wheelDir --require-hashes -r $lock
if ($LASTEXITCODE -ne 0) { throw 'Hash-locked offline wheel installation failed' }
if (!(Test-Path (Join-Path $root '.runtime\sample.db'))) {
    & $venvPython -m pem --init-sample --data-dir (Join-Path $root '.runtime')
    if ($LASTEXITCODE -ne 0) { throw 'Sample ledger creation failed' }
}
$env:MPLCONFIGDIR = Join-Path $root '.runtime\matplotlib'
& $venvPython -m pem --sample --smoke --data-dir (Join-Path $root '.runtime')
if ($LASTEXITCODE -ne 0) { throw 'Tk smoke launch failed' }
Write-Output 'Setup finished. Your ledger.db was not touched.'
