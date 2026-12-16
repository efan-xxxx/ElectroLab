param([Parameter(Mandatory)][string]$Zip, [switch]$Origin, [int]$ProbeTimeoutSeconds=420)
$ErrorActionPreference = 'Stop'
$archive = (Resolve-Path -LiteralPath $Zip).Path
$folder = Join-Path ([IO.Path]::GetTempPath()) ("ElectroLab " + [char]0x9a8c + [char]0x6536 + " " + [guid]::NewGuid())
Expand-Archive -LiteralPath $archive -DestinationPath $folder
$exe = Join-Path $folder 'ElectroLabStudio/ElectroLabStudio.exe'
$binary = [IO.File]::ReadAllBytes($exe)
$pe = [BitConverter]::ToInt32($binary, 60)
if ([BitConverter]::ToUInt16($binary, $pe+4) -ne 0x8664 -or [BitConverter]::ToUInt16($binary, $pe+92) -ne 2) {
    throw 'Expected x64 Windows GUI subsystem'
}
Write-Output "Extracted package: $folder"
$archiveResults = Join-Path $PSScriptRoot ('artifacts/release-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $archiveResults | Out-Null
$start = New-Object Diagnostics.ProcessStartInfo
$start.FileName = $exe
$start.WorkingDirectory = $folder
$start.UseShellExecute = $true
$window = [Diagnostics.Process]::Start($start)
try {
    $limit = (Get-Date).AddSeconds(45)
    do {
        Start-Sleep -Milliseconds 250
        $window.Refresh()
    } until ($window.HasExited -or $window.MainWindowTitle -eq 'ElectroLab Studio' -or (Get-Date) -gt $limit)
    if ($window.HasExited -or $window.MainWindowTitle -ne 'ElectroLab Studio') { throw 'GUI startup failed' }
    if (!$window.CloseMainWindow() -or !$window.WaitForExit(10000)) { throw 'GUI close failed' }
} finally {
    if (!$window.HasExited) { $window.Kill() }
    $window.Dispose()
}
function Invoke-Probe([string]$name, [string]$option) {
    $output = Join-Path $folder $name
    $previousLocalData = $env:LOCALAPPDATA
    try {
        $env:LOCALAPPDATA = Join-Path $folder ("Probe settings " + $name)
        $process = Start-Process -FilePath $exe -WorkingDirectory $folder -WindowStyle Hidden -PassThru -ArgumentList "--verify-release `"$output`" $option"
    } finally {
        $env:LOCALAPPDATA = $previousLocalData
    }
    if (!$process.WaitForExit($ProbeTimeoutSeconds*1000)) { $process.Kill(); throw 'Release test timed out' }
    Copy-Item -LiteralPath $output -Destination (Join-Path $archiveResults $name) -Recurse
    Get-Content -LiteralPath (Join-Path $output verification.json)
    if ($process.ExitCode) { throw 'Release test failed' }
}
Write-Output "Archived test outputs: $archiveResults"
if ($Origin) { Invoke-Probe 'Origin test' '--origin' }
$extension = @(Get-ChildItem -LiteralPath (Join-Path $folder 'ElectroLabStudio/_internal/OriginExt') -Filter '*.pyd' -Recurse)
if ($extension.Count -lt 1) { throw 'Missing Origin extension' }
# Simulate unavailable automation only in the disposable extraction.
try {
    foreach ($file in $extension) { Rename-Item -LiteralPath $file.FullName -NewName ($file.Name + '.disabled') }
    Invoke-Probe 'Mock test' '--unavailable'
} finally {
    foreach ($file in $extension) {
        if (Test-Path -LiteralPath ($file.FullName + '.disabled')) {
            Rename-Item -LiteralPath ($file.FullName + '.disabled') -NewName $file.Name
        }
    }
}
# Only remove the disposable extraction created by this invocation.
$actual = Get-Item -LiteralPath $folder
$tempRoot = (Get-Item -LiteralPath ([IO.Path]::GetTempPath())).FullName.TrimEnd('\')
if ($actual.Parent.FullName.TrimEnd('\') -eq $tempRoot -and
    $actual.Name -match '^ElectroLab .+ [0-9a-f-]{36}$' -and
    (Test-Path -LiteralPath (Join-Path $archiveResults 'Mock test/verification.json'))) {
    Remove-Item -LiteralPath $actual.FullName -Recurse -Force
}
