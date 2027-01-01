# MathForge — Windows release

The desktop distribution targets 64-bit Windows 10/11. The installer
requires no administrator privileges. The portable distribution is a folder,
not a single executable: both bundles contain the Python runtime and libraries.
User data remains in the per-user V2 data directory (including data created
by earlier V2 builds); portable does not mean that history travels with the ZIP.

## Architecture

- MathForge.exe: windowed Qt application.
- worker/MathForgeWorker.exe: console bootloader with private stdin/stdout
  pipes. Existing QProcess timeout, memory limit and cancellation apply.
  Workers force a single OpenBLAS/OpenMP thread before numerical imports to
  prevent CPU-count-dependent Windows startup memory allocations.
- _internal directories: bundled dependencies, Qt plugins and fonts.
- LICENSE: MathForge's GPL-3.0-only license.
- README, screenshots, usage guide, benchmarks, contributing guide, changelog
  and release guide.
  Their relative layout is preserved in both distributions.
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
silent fallback when testing Qt raster is a release failure. Both smoke runs
require the bundled OpenGL backend to import and use the 3D compatibility
canvas in headless Qt. Native Windows GPU rotation and fallback are separate
manual release checks. Smoke checks deliberately supply conflicting BLAS
thread settings and report peak sampled RSS, private committed memory and
the worker budget. Use `-TestInstaller` **only**
on a disposable test VM or CI runner: Inno Setup registers an installation
for the current user, and the test uninstalls it afterward.

## Review and publish

1. Run the Windows release workflow manually for the reviewed commit. Wait for tests,
   packaging, frozen GUI and worker smoke tests, installer installation,
   installed GUI/worker smoke tests, and uninstall to pass.
2. Download the Actions artifact within 14 days (the workflow's retention period).
   Unzip it and verify both archives against
   SHA256SUMS.txt (PowerShell: `Get-FileHash -Algorithm SHA256 <file>`).
3. On a clean Windows computer or VM without Python, use the app offline.
   Verify icon, DPI, Start menu, calculator, symbolic calculus, graph,
   cancellation/recovery, history persistence and uninstall. Check GPU
   rotation/zoom, then launch with MATHFORGE_SURFACE_RENDERER=matplotlib
   and verify that the same geometries can be plotted.
4. Before distributing binaries, inspect the actual frozen artifact. Confirm
   the licenses and notices for the Python runtime, bundled wheels, native
   libraries, Qt plugins and fonts. Some wheels omit license files; retrieve
   missing notices from the corresponding upstream releases. Include the
   applicable license texts, acknowledgements and any required notices in the
   distribution. For Qt/PySide6, provide access to the exact corresponding
   source (including any downstream patches and build/installation information),
   and preserve users' ability to replace the LGPL libraries. The generated
   THIRD_PARTY index is a starting point, not a compliance certificate.
5. Merge the reviewed PR into main. Then deliberately tag the merged commit:

```powershell
git switch main
git pull --ff-only
# Confirm pyproject.toml has the intended new release version first.
$version = python -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
$tag = "v$version"
if (git tag --list $tag) { throw "Release tag already exists; do not retag" }
git tag -a $tag -m "MathForge $version"
git push origin $tag
```

The tag build verifies the package version, reruns the release checks, then
creates a **draft** GitHub release with the installer, portable ZIP and checksums.
Manual builds never publish. Before making the draft public, verify its artifacts
and provide clear access to the exact corresponding source, including MathForge's
build scripts and any source required for bundled components. Do not publish the
draft until the notice and source checks are complete. Tag only after the
clean-machine review.

## Known limitations

- The application and installer are unsigned; authenticity depends on the
  trusted repository and checksums. Do not bypass Windows security policies.
- The worker is process isolation, not a full OS sandbox. Complex expressions
  can be rejected, time out or remain unevaluated. No universal CAS guarantees.
- The installer preserves the existing local database. Back up important
  history before changing versions.
- The native GPU path depends on the system graphics driver. A compatibility
  renderer is available if OpenGL cannot initialize.
