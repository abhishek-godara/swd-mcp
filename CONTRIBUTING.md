# Contributing to `swd-mcp`

Thank you for helping improve `swd-mcp` (`https://github.com/abhishek-godara/sw-cad-ai`).

## Authorship & Transparency

`swd-mcp` is **human-architected, AI-assisted, and multi-agent swarm built**. AI-assisted pull requests are welcome, provided you:
- State clearly in the PR description if AI tools were used to write or refactor code.
- Actually run the relevant tests (and live SolidWorks checks when touching COM/UIA/C# code).
- Do not submit unverified boilerplate, fake benchmark numbers, or speculative API calls you did not check against SolidWorks interop headers or tests.

## Good First Issues

High-value contributions that do not require rewriting core COM plumbing:

1. **Localized plane-name & UI label maps** — Document and map standard plane names (`Front`/`Top`/`Right`), default feature names, and common `#32770` dialog strings for German (`de`), French (`fr`), Spanish (`es`), Chinese (`zh`), Japanese (`ja`), and other SolidWorks locales.
2. **Catalog parity & schema tests** — Add offline unit tests validating `src/sw_cad_ai/bridge/sw_catalog.py` action parameters, workbench coverage, manifest JSON/YAML schemas, or edge cases in perception heatmaps/diffs.
3. **Prompt Gallery additions** — Add ethical **"Learn-by-Inspecting"** entries to [`docs/gallery/starter-prompts.md`](docs/gallery/starter-prompts.md) following the exact academic-integrity, Grill-First (no hardcoded fastener/clearance recipes!), Feature Tree Study Guide, and Break-and-Modify format.
4. **SolidWorks 2020–2025 compatibility reports** — Test on your licensed version, UI locale, or MCP client and submit a report using the **SolidWorks Compatibility Report** issue template with redacted `swd-doctor --json` output.
5. **Documentation & client config improvements** — Keep setup instructions accurate across Claude Desktop, Claude Code, Cursor, VS Code (`.mcp.json` vs legacy `.vscode/mcp.json`), Gemini CLI, Antigravity, and Codex CLI.

## Offline CI vs. Live SolidWorks Verification

GitHub-hosted `windows-latest` runners do **not** have SolidWorks installed. Keep both checks honest in every PR:

### 1. Offline Checks (Runs in GitHub Actions CI & Locally)
```powershell
# Editable install (core + offline test deps)
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" isofits pillow trimesh pywin32 pyyaml

# Offline pytest suite (matches .github/workflows/ci.yml)
.\.venv\Scripts\python.exe -m pytest -q `
  --ignore=tests/test_dotnet_bridge.py `
  --ignore=tests/test_step_auditor.py `
  --ignore=tests/test_kinematics_and_access.py `
  --ignore=tests/test_assembly_blueprint_and_takeover.py `
  --ignore=tests/test_smoke.py

# Read-only environment check (never launches SolidWorks)
.\.venv\Scripts\swd-doctor.exe --json
```

If you also installed the optional heavy CAD wheels (`pip install -e ".[dev,cad]"`), run the full local pytest suite:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

### 2. Live SolidWorks Verification (Required for COM / C# / UIA / GUI Changes)
GitHub CI skips `.NET 8` compilation when `SolidWorks.Interop.sldworks.dll` is absent. Before merging changes under `dotnet/SwCadAi.DotNetBridge/`, `src/sw_cad_ai/bridge/`, or `swd-engineering`:

- [ ] `dotnet build dotnet/SwCadAi.DotNetBridge/SwCadAi.DotNetBridge.csproj -c Release` succeeds with **0 warnings / 0 errors**.
- [ ] Tested against a single visible `SLDWORKS.exe` (never spawned duplicates; record exact SolidWorks version & UI locale in the PR).
- [ ] Visible tab count stays `<= 2` before and after the action (`get_sw_health_and_memory`).
- [ ] No unhandled `#32770` dialogs left open (`list_sw_dialogs`).
- [ ] `GetWhatsWrong` checked after feature/mate edits, and temporary test docs/scratch files cleaned up.
- [ ] C# `/action-names` count stays in sync with Python `SOLIDWORKS_ACTION_CATALOG` (`tests/test_v30_full_parity.py`).
- [ ] Screenshot/perception tools checked visually (no black captures, no UTF-8 BOM bugs in `.meta.json`, no clipped overlays).

## Pull Request Hygiene

- **Keep PRs focused:** One logical change per PR; avoid mixing unrelated formatting or asset churn.
- **No proprietary files or personal paths:** Never commit `.SLDPRT`/`.SLDASM` customer files, hardcoded `C:\Users\<name>\...` paths, or unredacted `~/.swd_mcp/logs` dumps.
- **Zero-hardcoding rule for `swd-engineering`:** Do not embed hardcoded fastener sizes, clearance tables, bearing numbers, or printer recipes in `skills/swd-engineering/` or starter prompts.
- **Preserve safety rails:** Do not weaken `1` `SLDWORKS.exe` binding, `<= 2` tab enforcement, `Dispatch` blocking, PID-locked Win32/UIA, or secret redaction.
- **Validate manifests & scripts:** Verify edits to `server.json`, `glama.json`, `mcpb/manifest.json`, `.github/**/*.yml`, and `*.ps1` parse cleanly before opening a PR.
- **Security reports:** Never file public vulnerability issues — follow [`SECURITY.md`](SECURITY.md).

## License

By contributing, you agree that your contributions will be licensed under the repository's [PolyForm Noncommercial License 1.0.0](LICENSE).
