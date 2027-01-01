# Contributing to MathForge

Bug reports, fixes, tests and documentation improvements are welcome.

## Report an issue

Include the MathForge version or commit, operating system, workspace, exact input and operation settings, expected result and actual result. For a crash or visual issue, include an error message or screenshot if useful. Remove private data from reports.

Discuss substantial changes in an issue before starting them.

## Development setup

Use Python 3.12. On Windows, open PowerShell in the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m mathforge
```

## Project layout

| Path | Responsibility |
| --- | --- |
| `src/mathforge/engine/` | Restricted mathematical input, symbolic and numerical computation, solution steps |
| `src/mathforge/application/` | Calculation requests, results, dispatch, worker protocol |
| `src/mathforge/ui/` | Qt workspaces, rendering and worker supervision |
| `src/mathforge/storage/` | Local SQLite library and versioned saved documents |
| `tests/` | Engine, protocol, storage and UI regression tests |
| `benchmarks/` | Computation and rendering measurements |
| `packaging/` | Windows executable, installer and release verification |

The engine does not depend on Qt. Expensive calculations run in a supervised local process; bounded basic arithmetic can run synchronously. Keep numerical geometry and mathematical results separate from their display. Preserve original domain restrictions and distinguish exact results from estimates. Do not execute user input as Python code.

## Before opening a pull request

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
$env:QT_QPA_PLATFORM = "offscreen"
$env:QT_QPA_FONTDIR = "$env:WINDIR\Fonts"
.\.venv\Scripts\python.exe -m pytest
Remove-Item Env:QT_QPA_PLATFORM, Env:QT_QPA_FONTDIR
```

- Branch from `main` and target `main` in the pull request.
- Keep changes focused. Add regression tests for mathematical behavior, domain restrictions and storage compatibility as applicable.
- Describe what changed and how you tested it. Include actual screenshots for visual changes.
- Do not claim a GUI or packaging check passed unless it was run.

GitHub Actions **MathForge CI** runs Linux lint, formatting and tests on pull requests to `main` when the repository is public. In private mode, checks remain manual. Linux and Windows are available on demand from the Actions tab. First-time contributors may need a maintainer to approve a workflow run.

Use native Windows validation for desktop or graphics changes. See [release instructions](packaging/RELEASE.md) for packaging checks; do not push a release tag during ordinary development.

Contributions to MathForge are made under the project's [GPL-3.0-only license](LICENSE).
