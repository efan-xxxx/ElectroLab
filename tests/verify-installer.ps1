param([Parameter(Mandatory)][string]$Msi)
$ErrorActionPreference = 'Stop'
$package = (Resolve-Path -LiteralPath $Msi).Path
$path = Join-Path $env:LOCALAPPDATA 'Programs/ElectroLab Studio'
$links = @(
    (Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'ElectroLab Studio.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'ElectroLab Studio.lnk')
)
foreach ($item in @($path) + $links) {
    if (Test-Path -LiteralPath $item) { throw "Existing installation or shortcut: $item" }
}
$logRoot = Join-Path $PSScriptRoot ("artifacts/StudioMSI-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $logRoot | Out-Null
function Invoke-Msi([string]$action) {
    $log = Join-Path $logRoot ($action + '.log')
    $result = Start-Process msiexec.exe -WindowStyle Hidden -PassThru -Wait -ArgumentList "/$action `"$package`" /qn /norestart /L*v `"$log`""
    if ($result.ExitCode -ne 0) { throw "MSI $action failed: $($result.ExitCode). See $log" }
}
Invoke-Msi i
try {
    $exe = Join-Path $path ElectroLabStudio.exe
    if (!(Test-Path -LiteralPath $exe)) { throw 'Installed EXE missing' }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($link in $links) {
        if (!(Test-Path -LiteralPath $link)) { throw "Missing shortcut $link" }
        if ($shell.CreateShortcut($link).TargetPath -ne $exe.Replace('/','\')) { throw "Invalid shortcut $link" }
    }
} finally { Invoke-Msi x }
foreach ($item in @($exe) + $links) {
    if (Test-Path -LiteralPath $item) { throw "Uninstall left $item" }
}
Write-Output "MSI install, both shortcuts and uninstall passed. Logs: $logRoot"
