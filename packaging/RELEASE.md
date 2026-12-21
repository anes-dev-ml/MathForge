# MathForge 1.0.0 — Windows release

The first desktop distribution targets 64-bit Windows 10/11. The installer
requires no administrator privileges. The portable distribution is a folder,
not a single executable: both bundles contain the Python runtime and libraries.
User data is still stored locally in Qt's AppLocalDataLocation; portable does
not mean that history travels with the ZIP.

## Architecture

- MathForge.exe: windowed Qt application.
- worker/MathForgeWorker.exe: console bootloader with private stdin/stdout
  pipes. Existing QProcess timeout, memory limit and cancellation apply.
- _internal directories: bundled dependencies, Qt plugins and fonts.
- THIRD_PARTY: package notices and available upstream license files.
- BUILD-DEPENDENCIES.txt: actual build environment versions.

## Build on a Windows x64 machine

Use Python 3.12 x64 and Inno Setup 6 (ISCC.exe). From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/windows-release.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps --no-build-isolation
.\packaging\build-windows.ps1 -Python .\.venv\Scripts\python.exe
```

The dependency list contains explicit version pins, not wheel hashes. Inno
Setup and the hosted runner image can change; this is not a bit-reproducible
build. The build tests the actual executable with a separate temporary
working directory and an in-memory database. The frozen GUI smoke test runs
with both the default Qt raster 2D renderer and the Matplotlib fallback. A
silent fallback when testing Qt raster is a release failure. Use `-TestInstaller` **only**
on a disposable test VM or CI runner: Inno Setup registers an installation
for the current user, and the test uninstalls it afterward.

## Review and publish

1. Open the Windows release workflow for the release PR. Wait for tests,
   packaging, frozen GUI and worker smoke tests, installer installation,
   installed GUI/worker smoke tests, and uninstall to pass.
2. Download the Actions artifact. Unzip it and verify both archives against
   SHA256SUMS.txt (PowerShell: `Get-FileHash -Algorithm SHA256 <file>`).
3. On a clean Windows computer or VM without Python, use the app offline.
   Verify icon, DPI, Start menu, calculator, symbolic calculus, graph,
   cancellation/recovery, history persistence and uninstall.
4. Before distributing publicly, review upstream licensing and source
   distribution obligations. The generated notices are a starting point, not
   a complete license compliance audit.
5. Merge the reviewed PR into main. Then deliberately tag the merged commit:

```powershell
git switch main
git pull --ff-only
git tag -a v1.0.0 -m "MathForge 1.0.0"
git push origin v1.0.0
```

The tag build verifies the package version, reruns the release checks, then
creates the GitHub release with the installer, portable ZIP and checksums.
PR builds never publish. Tag only after the clean-machine review.

## Known limitations

- The application and installer are unsigned; authenticity depends on the
  trusted repository and checksums. Do not bypass Windows security policies.
- The worker is process isolation, not a full OS sandbox. Complex expressions
  can be rejected, time out or remain unevaluated. No universal CAS guarantees.
- The installer preserves the existing local database. Back up important
  history before changing versions.
- Existing source-development mode remains supported.
