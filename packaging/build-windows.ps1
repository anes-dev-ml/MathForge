# Requires Python 3.12 x64 with the pinned release environment and Inno Setup 6.
param([string]$Python = "python", [switch]$TestInstaller)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Set-Location (Join-Path $PSScriptRoot "..")

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed (exit $LASTEXITCODE)" }
}

$version = & $Python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid project version" }
Invoke-Checked $Python @("-c", "import sys,struct; assert sys.platform=='win32' and sys.version_info[:2]==(3,12) and struct.calcsize('P')==8")
Invoke-Checked $Python @("-m", "pip", "check")

# The GUI bootloader has no console streams. The worker uses a separate console
# bootloader, with its own internal directory and no desktop dependencies.
$root = (Get-Location).Path
$assets = Join-Path $root "src\mathforge\assets"
$icon = Join-Path $assets "mathforge.ico"
$common = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onedir")
New-Item -ItemType Directory -Force build\gui-spec, build\worker-spec | Out-Null
Invoke-Checked $Python ($common + @(
    "--windowed", "--name", "MathForge", "--distpath", "dist",
    "--workpath", "build\gui", "--specpath", "build\gui-spec",
    "--icon", $icon,
    "--add-data", "${assets}:mathforge/assets",
    "--copy-metadata", "mathforge",
    "--hidden-import", "matplotlib.backends.backend_qtagg",
    "--hidden-import", "matplotlib.backends.backend_agg",
    "--collect-data", "pyqtgraph",
    "--hidden-import", "pyqtgraph",
    "--hidden-import", "pyqtgraph.opengl",
    "--hidden-import", "OpenGL.platform.win32",
    "--collect-submodules", "OpenGL.arrays",
    "--exclude-module", "PyQt5", "--exclude-module", "PyQt6",
    "--exclude-module", "PySide2", "--exclude-module", "tkinter",
    "src\mathforge\__main__.py"
))
Invoke-Checked $Python ($common + @(
    "--console", "--name", "MathForgeWorker", "--distpath", "build\worker-dist",
    "--workpath", "build\worker", "--specpath", "build\worker-spec",
    "--exclude-module", "PySide6", "--exclude-module", "matplotlib",
    "--exclude-module", "pyqtgraph",
    "--exclude-module", "OpenGL",
    "--exclude-module", "tkinter", "packaging\worker_entry.py"
))
Copy-Item -Recurse "build\worker-dist\MathForgeWorker" "dist\MathForge\worker"

# Include dependency metadata and license files available in installed wheels.
Invoke-Checked $Python @("packaging\collect-notices.py", "dist\MathForge\THIRD_PARTY")
Copy-Item "LICENSE" "dist\MathForge\LICENSE"
Copy-Item "README.md" "dist\MathForge\README.md"
Copy-Item "CHANGELOG.md" "dist\MathForge\CHANGELOG.md"
Copy-Item "CONTRIBUTING.md" "dist\MathForge\CONTRIBUTING.md"
New-Item -ItemType Directory -Force "dist\MathForge\docs", "dist\MathForge\packaging" | Out-Null
Copy-Item "docs\USAGE.md", "docs\BENCHMARKS.md" "dist\MathForge\docs"
New-Item -ItemType Directory -Force "dist\MathForge\docs\screenshots" | Out-Null
Copy-Item "docs\screenshots\*.webp" "dist\MathForge\docs\screenshots"
Copy-Item "packaging\RELEASE.md" "dist\MathForge\packaging\RELEASE.md"
& $Python -m pip freeze --exclude-editable | Set-Content "dist\MathForge\BUILD-DEPENDENCIES.txt" -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw "pip freeze failed" }

$env:QT_QPA_PLATFORM = "offscreen"
Invoke-Checked $Python @("packaging\verify-windows.py", "dist\MathForge", $version)

$release = "dist\release"
New-Item -ItemType Directory -Force $release | Out-Null
$portable = Join-Path $release "MathForge-$version-windows-x64-portable.zip"
if (Test-Path $portable) { Remove-Item $portable }
Compress-Archive -Path "dist\MathForge" -DestinationPath $portable -CompressionLevel Optimal
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
    $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if (-not $compiler) { throw "Inno Setup 6 compiler (ISCC.exe) not found." }
    $iscc = $compiler.Source
}
Invoke-Checked $iscc @("/DAppVersion=$version", "packaging\mathforge.iss")

$setup = (Resolve-Path (Join-Path $release "MathForge-$version-windows-x64-setup.exe")).Path
# Installation testing changes the current user installation record. Use only on a disposable runner.
if ($TestInstaller) {
    $testInstall = Join-Path ([System.IO.Path]::GetTempPath()) ("MathForge release test " + [guid]::NewGuid())
    try {
        $install = Start-Process -FilePath $setup -ArgumentList @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$testInstall`"", "/TASKS=") -Wait -PassThru
        if ($install.ExitCode -ne 0) { throw "Installer failed: $($install.ExitCode)" }
        Invoke-Checked $Python @("packaging\verify-windows.py", $testInstall, $version)
    }
    finally {
        $uninstaller = Join-Path $testInstall "unins000.exe"
        if (Test-Path $uninstaller) {
            $uninstall = Start-Process -FilePath $uninstaller -ArgumentList @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART") -Wait -PassThru
            if ($uninstall.ExitCode -ne 0) { throw "Uninstaller failed: $($uninstall.ExitCode)" }
        }
    }
}
Get-ChildItem $release -File | Where-Object { $_.Name -in @((Split-Path $portable -Leaf), (Split-Path $setup -Leaf)) } |
    Sort-Object Name | ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)" } |
    Set-Content (Join-Path $release "SHA256SUMS.txt") -Encoding ascii
