# MathForge

A Windows-first, fully offline mathematical workstation.

**Development status:** Exact arithmetic (0.0.2). The desktop calculator supports rational arithmetic,
integer powers and safe mathematical input.

See [the project blueprint](docs/PROJECT_BLUEPRINT.md) for the architecture,
design direction, planned features, and contribution workflow.

## Run locally on Windows

Install Python 3.12 (64-bit). From the repository root, open PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m mathforge
```

This uses the virtual environment directly, so PowerShell activation is
not required. Installation needs internet access to retrieve dependencies.
The installed app does not use network services.

### Exact arithmetic

- Type an expression and press **Enter**, **Ctrl+Enter** or **Calculate**.
- Copy the exact result, clear the field, or use **Ctrl+L** to refocus it.
- Supports integer and ordinary decimal literals, parentheses, unary signs,
  addition, subtraction, multiplication, division, and integer powers
  (`^` or `**`). Unicode multiplication, division and minus are accepted.
- Examples: `1/3 + 1/6` → `1/2`, `0.1 + 0.2` → `3/10`,
  `(2/3)^-2` → `9/4`.
- Invalid syntax, division by zero, and resource limits produce a visible error.
  This phase deliberately rejects variables, calls, scientific notation,
  implicit multiplication and non-integer exponents; later modules will add
  richer mathematics.
- Arithmetic limits: 512 input characters, 128 AST nodes, depth 32,
  64 literal digits, absolute integer exponent 128, and 4096-bit rational
  numerator/denominator. Powers use a conservative size estimate, so some
  mathematically valid inputs are rejected. Zero to the zero or a negative
  power is reported as undefined. There is no raw-code evaluation.

All computation in this slice is tightly bounded and runs synchronously.
General symbolic computations will require supervised cancellable workers.

## Run quality checks on Windows

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest
Remove-Item Env:QT_QPA_PLATFORM
```

Direct dependencies are pinned for this initial Python 3.12 baseline. A full
transitive lock, offline installer and native Windows visual validation are
future steps. Windows CI runs lint, formatting and desktop smoke tests.

## Development workflow

Create one feature branch per vertical slice. Open each PR against `main`
and leave it unmerged for review. Do not introduce empty future layers or
scientific dependencies before they are needed.
