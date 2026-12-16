param([switch]$InstallDependencies, [switch]$Installer, [switch]$Origin)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.release-venv/Scripts/python.exe'
    if (!(Test-Path $python)) {
        py -3.12 -m venv .release-venv
        if ($LASTEXITCODE) { throw 'Failed to create build environment' }
        $InstallDependencies = $true
    }
    if ($InstallDependencies) {
        & $python -m pip install -r packaging/requirements-win64.txt
        if ($LASTEXITCODE) { throw 'Dependency installation failed' }
    }
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot 'build/cache'
    $version = & $python -c "from electrolab import __version__; print(__version__)"
    $dist = "dist/$version"
    & $python -m PyInstaller --clean --noconfirm --distpath $dist --log-level WARN ElectroLabStudio.spec
    if ($LASTEXITCODE) { throw 'PyInstaller build failed' }
    $version = & $python -c "from electrolab import __version__; print(__version__)"
    New-Item -Force -ItemType Directory release | Out-Null
    $zip = "release/ElectroLabStudio-$version-win64.zip"
    & $python -m zipfile -c $zip "$dist/ElectroLabStudio"
    if ($LASTEXITCODE) { throw 'ZIP creation failed' }
    Get-Item $zip
    if ($Installer) {
        & (Join-Path $PSScriptRoot 'tests/verify-release.ps1') -Zip $zip -Origin:$Origin
        & $python packaging/make_installer.py
        if ($LASTEXITCODE) { throw 'MSI build failed' }
    }
} finally { Pop-Location }
