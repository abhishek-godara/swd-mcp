<p align="center">
  <img src="assets/swd-mcp-hero.svg" alt="swd-mcp — Early-Bound .NET 8 SolidWorks MCP Server" width="100%" />
</p>

<p align="center">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-0ea5e9.svg?style=flat-square" alt="PolyForm Noncommercial 1.0.0" /></a>
  <a href="./.github/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-Offline%20%26%20.NET%208%20Build-22c55e.svg?style=flat-square" alt="Offline CI and .NET 8 Build" /></a>
  <a href="#verified-vs-unverified"><img src="https://img.shields.io/badge/SolidWorks%202026-Verified%20Live-16a34a.svg?style=flat-square" alt="SolidWorks 2026 Verified Live" /></a>
  <a href="./SECURITY.md"><img src="https://img.shields.io/badge/transport-Local%20stdio%20Only-f59e0b.svg?style=flat-square" alt="Local stdio Only" /></a>
  <a href="#architecture--how-it-was-built"><img src="https://img.shields.io/badge/built%20with-Antigravity%20%26%20Swarms-6366f1.svg?style=flat-square" alt="Built with Antigravity and Swarms" /></a>
</p>

**`swd-mcp` (`v3.2`)** is a source-available (**PolyForm Noncommercial 1.0.0** — free for individuals, students, hobbyists, and non-commercial research) SolidWorks MCP server pairing an **early-bound `.NET 8` STA sidecar** (referencing all **11** installed SolidWorks interop DLLs) with **closed-loop visual, geometric, and DOF verification** and hard session safety rails.

> **Engineering Notice:** Solver outputs, heatmaps, and calculation receipts are **decision support only** — critical, load-bearing, or safety-relevant designs require review by a qualified/licensed engineer.

---

## Why `swd-mcp` Exists

Most SolidWorks MCP servers rely on late-bound `pywin32` and dump 150–196 flat tools into an AI client's context window with no empirical verification loop. `swd-mcp` takes a different architecture:

1. **Compile-Time Early Binding & Progressive Tool Surface:** A dedicated `.NET 8` x64 STA sidecar (`IOleMessageFilter` + Win32 dialog watchdog) references all **11** installed SolidWorks interop assemblies (`sldworks`, `swconst`, `swcommands`, `cosworks`, `swmotionstudy`, `swdimxpert`, `sw3dprinter`, `SWRoutingLib`, `sldcostingapi`, `dsgnchk`, `sustainability`). The MCP server exposes **54 eager Tier-1 tools** backed by **248 typed catalog actions across 14 workbenches** and **3,523 reflected `swCommands_e`** — keeping context lean while retaining full desktop reach.
2. **Closed-Loop Truth Instead of Blind Guessing:** After edits, agents verify geometry deterministically via outward-verified face/bore catalogs, pairwise `ClosestDistance` clearance checks, empirical `±X/±Y/±Z/±R` **DOF wiggle** probes, motion sweeps, visual red/green diffs, and pure-NumPy overhang/wall-thickness heatmaps — never eyeballing millimeters from raw screenshots.
3. **Hard Runtime Guardrails:** Enforces `1` `SLDWORKS.exe`, `<= 2` visible tabs, RAM/hang checks, explicit dialog-button selection, PID-locked DPI-aware Set-of-Mark UIA (`som_id`), `snapshot_assembly`/`assembly_diff` checkpoints, and local secret-redacted JSONL logging.

<p align="center">
  <img src="assets/swd-mcp-architecture.svg" alt="swd-mcp architecture diagram showing clients, 5-tier control ladder, .NET 8 STA sidecar, 11 interop DLLs, and closed-loop verification" width="100%" />
</p>

---

## Visual Perception & Geometry Truth

`swd-mcp` ships built-in visual perception helpers (`sw_cad_ai.perception`) so both human reviewers and multimodal AI clients can inspect manufacturability, UI targets, and geometry deltas in a single glance:

<table width="100%">
  <tr>
    <td width="50%" align="center">
      <img src="assets/samples/heatmap_overhang.png" alt="Overhang heatmap sample render" width="100%" /><br />
      <strong>Overhang Heatmap</strong><br />
      <sub><code>render_dfam_heatmap(..., mode="overhang")</code></sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/samples/heatmap_wall_thickness.png" alt="Wall thickness heatmap sample render" width="100%" /><br />
      <strong>Wall-Thickness Heatmap</strong><br />
      <sub><code>render_dfam_heatmap(..., mode="wall_thickness")</code></sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="assets/samples/visual_diff_sample.png" alt="Visual diff overlay sample render" width="100%" /><br />
      <strong>Before/After Visual Diff</strong><br />
      <sub><code>compare_visual_diff(...)</code> highlighting shifted features</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/samples/som_grid_sample.png" alt="Set-of-Mark overlay with pixel coordinate grid sample render" width="100%" /><br />
      <strong>Set-of-Mark + Coordinate Grid</strong><br />
      <sub><code>annotate_som_overlay(...)</code> with numbered <code>som_id</code> targets</sub>
    </td>
  </tr>
</table>

<p align="center">
  <sub><strong>Sample honesty note:</strong> The four images above are deterministic sample renders produced offline by <code>sw_cad_ai.perception</code> via <a href="./scripts/generate_readme_assets.py"><code>scripts/generate_readme_assets.py</code></a> on synthetic CAD-like geometry and wireframe UI panels — not edited mockups.</sub>
</p>

### Live SolidWorks 2026 (`34.0.0`) Re-Verification Snapshot

| Check | Live Result (Release `.NET 8` Sidecar, Windows 11 x64, EN) |
| --- | --- |
| BOM-free `.meta.json` + `annotate_som_overlay` | **PASS** — strict UTF-8 JSON (`has_bom=false`), `annotated_count=25`, `skipped_count=0` |
| `gui_capture_window` (`BitBlt` fallback) | **PASS** — `1568×1032` non-black capture (`mean_rgb=211.68`, `pct_exact_black=0.112%`), `dpi_awareness=per_monitor_v2` |
| Planar normals & hole sense (`60×40×20` block, `Ø16` thru) | **PASS** — `6/6` planar normals outward; hole `is_likely_hole=true`, `height_mm=20.2037` (`0.20 mm` `face.GetBox()` slack) |
| Pin bore/height classification (`Ø15.5×30` pin) | **PASS** — `is_likely_hole=false`, `height_mm=30.0`, top/bottom normals outward |
| Spurious `#32770` template dialog filter | **PASS** — `spurious_count=0` across parts and fresh assembly |

---

## Safety Rails & Security Model

<p align="center">
  <img src="assets/swd-mcp-safety-rails.svg" alt="swd-mcp safety rails: 1 SLDWORKS.exe, <=2 visible tabs, RAM/hang/dialog gates, and snapshot/diff/redacted logs" width="100%" />
</p>

- **1 `SLDWORKS.exe` maximum:** Always binds to your running SolidWorks instance; never spawns zombie background processes and blocks raw `win32com.client.Dispatch` in `run_sw_python`.
- **`<= 2` visible document tabs:** Caps transient helper tabs so RAM stays predictable and active-document targeting does not drift onto stray `Assem1` tabs.
- **RAM, hang & dialog gates:** `get_sw_health_and_memory` warns below `2048 MB` free RAM or `>= 85%` host usage and checks hung state; `list_sw_dialogs` / `respond_sw_dialog` require explicit button choices rather than blind auto-dismissal.
- **Checkpoints & rollback:** `create_working_copy`, `snapshot_assembly`, and `assembly_diff` track `Transform2` and mate deltas; `execute_solidworks_action` inspects `GetWhatsWrong` and rolls back via `EditUndo2` on failure.
- **Local redacted telemetry (opt-out):** Tool calls are written locally to `~/.swd_mcp/logs/sessions/<YYYY-MM-DD>/<session_id>.jsonl` with secret redaction. Override the path with `SWD_LOG_DIR`, or disable completely with `SWD_LOGGING=0`.

> [!WARNING]
> **Why Local `stdio` Only — Do Not Tunnel to Web ChatGPT / Claude.ai**
>
> A SolidWorks MCP server with `run_sw_python`, PID-locked Win32 GUI control, and file export is equivalent to **local code execution as your Windows user**. Exposing local MCP servers over HTTP or public tunnels (ngrok / `cloudflared` / remote connectors) turns prompt injection or DNS rebinding (see **CVE-2025-49596** class risks) into workstation RCE. Keep `swd-mcp` strictly on **local `stdio`** with desktop clients — read the full threat model in [**`SECURITY.md`**](./SECURITY.md).

---

## 60-Second Windows Install (Non-Coders & Engineers)

**Prerequisites:** Windows 10/11 x64, a licensed desktop install of SolidWorks (verified on 2026), Python 3.11+ (or `uv`), and optionally the `.NET 8` SDK if building the sidecar locally.

### Option A: One-Line Installer (`install.ps1`)

Open PowerShell and run (preview first with `-DryRun` if you prefer inspecting [`install.ps1`](./install.ps1)):

```powershell
irm https://raw.githubusercontent.com/abhishek-godara/sw-cad-ai/main/install.ps1 | iex
```

From a local clone you can pass flags explicitly:

```powershell
.\install.ps1 -InstallSkill -Clients claude-desktop,cursor
```

### Option B: Claude Desktop `.mcpb` Drag-and-Drop

For non-coders using Claude Desktop on Windows: download the latest `.mcpb` bundle from [**GitHub Releases**](https://github.com/abhishek-godara/sw-cad-ai/releases) (packaged via [`scripts/publish_sidecar.ps1`](./scripts/publish_sidecar.ps1) and [`mcpb/manifest.json`](./mcpb/manifest.json)) and drag it into Claude Desktop Extensions.

> **SmartScreen note:** Self-compiled/community `.exe` sidecars are currently unsigned — verify release SHA-256 checksums or build directly from source if Windows SmartScreen prompts you.

### Option C: Multi-Client `swd-mcp setup` + Read-Only `swd-doctor`

Auto-configure any of the 7 supported local MCP clients with properly escaped absolute Windows paths and automatic timestamped `.bak` backups:

```powershell
swd-doctor                                   # strictly read-only; never launches SolidWorks
swd-doctor --json                            # machine-readable report for bug/compat issues
swd-mcp selftest                             # deterministic offline verification

swd-mcp setup --client all --dry-run         # preview every config change first
swd-mcp setup --client claude-desktop        # standard + Microsoft Store package path
swd-mcp setup --client claude-code           # ~/.claude.json (mcpServers)
swd-mcp setup --client cursor                # ~/.cursor/mcp.json (mcpServers)
swd-mcp setup --client vscode                # portable .mcp.json (mcpServers)
swd-mcp setup --client vscode-legacy         # legacy .vscode/mcp.json (servers + type: stdio)
swd-mcp setup --client gemini-cli            # ~/.gemini/settings.json (mcpServers)
swd-mcp setup --client antigravity           # ~/.gemini/config/mcp_config.json (mcpServers)
swd-mcp setup --client codex                 # ~/.codex/config.toml ([mcp_servers.swd-mcp])
swd-mcp setup --client antigravity --install-skill
```

<details>
<summary><strong>Manual developer install & .NET 8 sidecar build</strong></summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"
.\.venv\Scripts\pytest.exe -v

# Build the early-bound .NET 8 sidecar (requires SolidWorks API redist DLLs)
dotnet build dotnet/SwCadAi.DotNetBridge/SwCadAi.DotNetBridge.csproj -c Release
$env:SW_CAD_AI_BACKEND = "dotnet"
swd-mcp serve
```

Registry & packaging manifests live at [`server.json`](./server.json), [`glama.json`](./glama.json), and [`mcpb/manifest.json`](./mcpb/manifest.json).

</details>

---

## Verified vs. Unverified

| Environment / Feature | Status | Details |
| --- | --- | --- |
| SolidWorks **2026 (`34.0.0`)**, Windows 11 x64, English UI | **Verified Live** | Full `.NET 8` Release build, live STA sidecar, SoM capture, geometry catalog, hole/pin sense, DOF wiggle, dialog filter |
| Offline CI (Python + manifests + perception + CLI tests) | **CI Verified** | [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) runs on `windows-latest` — **no live SolidWorks** exists on GitHub-hosted runners |
| `.NET 8` build on GitHub-hosted runners | **Skipped on CI** | Runs automatically only when SolidWorks interop redist DLLs are present on the runner |
| SolidWorks **2022–2025** & non-English UI locales | **Beta / Community** | Not yet live-verified by maintainers; help by filing a [Compatibility Report](./.github/ISSUE_TEMPLATE/compatibility-report.yml) |
| Add-in DLLs (`cosworks`, `swmotionstudy`, `swdimxpert`, `sw3dprinter`, `SWRoutingLib`, `sldcostingapi`, `dsgnchk`, `sustainability`) | **Compiled / License-Gated** | Referenced at build time; runtime handlers fail closed with explicit `unavailable` messages when an add-in or license is absent |
| Web ChatGPT / Claude.ai / Gemini remote HTTP tunnels | **Unsupported** | Deliberately excluded from default flow due to RCE / DNS-rebinding risk (see [`SECURITY.md`](./SECURITY.md)) |
| macOS / Linux | **Unsupported** | SolidWorks COM is Windows-only (offline Python intent/solver/STEP tools can still be inspected separately) |

---

## Fair Ecosystem Comparison

Every project below has real strengths and serves slightly different needs. Data reflects public GitHub documentation and snapshots as of December 2026:

| Project | Stack / Binding | License | Tool Architecture | Verification & Safety | Notes |
| --- | --- | --- | --- | --- | --- |
| **`swd-mcp`** *(this repo)* | `.NET 8` early-bound STA (11 DLLs) + Python MCP | **PolyForm NC 1.0.0** | 54 eager + 248 catalog actions (14 workbenches) + 3,523 `swCommands_e` | Visual diffs, NumPy heatmaps, face/bore catalog, pairwise clearance, DOF wiggle, `1` SW / `<=2` tab / dialog / RAM rails, redacted JSONL logs | Active; SW 2026 verified live; local `stdio` only |
| [`wzyn20051216/solidworks-automation-skill`](https://github.com/wzyn20051216/solidworks-automation-skill) | Python COM / .NET scripts + AI Skill | Check repo | Skill-guided routines (parts, assemblies, drawings, BOM, exports) | Validation loops + capability gating (`capabilities.yaml`) | Broad desktop CAD skill ecosystem (incl. AutoCAD) |
| [`eyfel/mcp-server-solidworks`](https://github.com/eyfel/mcp-server-solidworks) *(SolidPilot)* | Python wrapper | AGPL-3.0 | Earlier flagship SolidWorks MCP | Historical reference only | **Archived read-only Dec 2, 2026**; moved to closed beta |
| [`vespo92/SolidworksMCP-TS`](https://github.com/vespo92/SolidworksMCP-TS) | TypeScript / Node.js COM + VBA macros | Check repo | Hybrid direct COM + auto-generated VBA macros | Macro-driven execution | Good option for Node.js/TS teams |
| [`andrewbartels1/SolidworksMCP-python`](https://github.com/andrewbartels1/SolidworksMCP-python) | Python + `pywin32` (late-bound) | Check repo | ~150+ flat MCP tools + async wrapper | `uvx ... selftest`, `install.ps1`, `on_demand` launch, Maker notes | Strong onboarding UX; larger flat tool list |
| [`hjbaard/SolidWorks-MCP`](https://github.com/hjbaard/SolidWorks-MCP) | Python + `pywin32` (late-bound) | MIT | Parametric modeling MCP tools | Mass / volume / bounding-box checks | Lightweight Python MIT starting point |

---

## Companion Engineering Skill (`swd-engineering`)

[`skills/swd-engineering/SKILL.md`](./skills/swd-engineering/SKILL.md) is a portable mechanical-design-engineer workflow that pairs with `swd-mcp` (installable via `--install-skill`). Its core rule is **zero hardcoding** — no baked-in fastener sizes, bearing types, clearance tables, or printer limits. Every engineering value is derived from user intent, first-principles physics, and fresh project-specific research cached locally.

| Mode | Trigger | Purpose |
| --- | --- | --- |
| **A. Existing Project Takeover** | Open / fix / improve an existing part or assembly | Safe inspection, snapshot, surgical edits |
| **B. Fresh Blank-Sheet Design** | Build a working mechanism or product from an idea | Feasibility → Grill-First → equations → verified build |
| **C. Hybrid (Frozen Anchor)** | Design custom parts around a frozen STEP/motor/frame | Preserve anchor geometry, verify clearances & joints |
| **D. Reverse-Engineer / Rebuild** | Turn a photo, sketch, datasheet, or dumb STEP into native SW | Parametric rebuild with datum-first feature tree |
| **E. Audit-Only (Read-Only)** | Review CAD, DfAM, mates, or Buy List | Zero edits; findings + evidence only |

- **Grill-First & Physical Feasibility Gate:** Defaults to `grill` for new/ambiguous builds (and pauses with alternatives when physics or process limits conflict). Passing `just-do-it` skips preference questions while keeping safety rails and impossibility checks active.
- **Batched Deep Research Routing:** When specs are missing or the user says *"I don't know"*, routes searches cleanly to web/browser/Deep Research rather than guessing.
- **Local Feedback Loop:** After builds or user corrections, `record_session_feedback` logs what worked or failed alongside session telemetry (`get_session_telemetry`, `export_feedback_bundle`) so issues can be traced back to tool, perception, skill, or knowledge gaps without leaving your PC.

---

## Student & Engineer Prompt Gallery

- **[`docs/gallery/starter-prompts.md`](./docs/gallery/starter-prompts.md)** — 10 CSWA/CSWP & mechanism starter prompts (Flanged Bracket, Spur Gear Pair, Planetary Gearbox, Geneva Drive, Universal Joint, Bench Vise, Pillow Block, Slider-Crank, Robotic Gripper, Shaft-Collar Clamp) with Grill-First prompts, FeatureManager study checklists, and break-and-modify lab challenges.
  - **Academic Integrity:** Use generated parametric models as an interactive **tutor** — drag the FeatureManager rollback bar to inspect planes, relations, and mates, then rebuild your own coursework submission independently under your school's AI policy.
- **[`docs/WEBSITE_AI_STUDIO_PROMPT.md`](./docs/WEBSITE_AI_STUDIO_PROMPT.md)** — Paste-ready prompt for building a static companion docs/config-generator site in Google AI Studio.

---

## Architecture & How It Was Built

`swd-mcp` is **human-architected and AI-assisted**, built using structured multi-agent swarms (Google Antigravity) for parallel C# interop modules, Python perception/CLI tooling, documentation, and live SolidWorks 2026 verification passes — with every build passing `.NET 8` compilation and offline/live verification gates.

- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — Core neuro-symbolic layering and data-flow notes
- [`CHANGELOG.md`](./CHANGELOG.md) — Release history from `v0.1.0` onward
- [`samples/`](./samples/) — Offline parametric demo fixtures ([`clean_bracket_assembly.step`](./samples/clean_bracket_assembly.step), [`flawed_bracket_assembly.step`](./samples/flawed_bracket_assembly.step), [`flawed_audit_report.md`](./samples/flawed_audit_report.md))
- [`research/`](./research/) — Domain research dossiers (CAD agents, papers, SolidWorks COM traps, DFM/standards, assembly audits, agent UX)

---

## Contributing & License

Contributions are welcome — see [**`CONTRIBUTING.md`**](./CONTRIBUTING.md), browse [**`good-first-issue`**](https://github.com/abhishek-godara/sw-cad-ai/labels/good-first-issue) (localized plane-name maps, catalog parity tests, Prompt Gallery entries, SW 2022–2025 verification), and submit environment results with the [**Compatibility Report template**](./.github/ISSUE_TEMPLATE/compatibility-report.yml) or bugs via [**Bug Report**](./.github/ISSUE_TEMPLATE/bug-report.yml). Security issues should follow [**`SECURITY.md`**](./SECURITY.md).

Released under the [**PolyForm Noncommercial License 1.0.0**](./LICENSE) — free for individual, student, hobbyist, and non-commercial research use. Commercial use requires separate written permission from the maintainer.

<sub><strong>Non-Affiliation Disclaimer:</strong> <code>swd-mcp</code> is an independent source-available project and is not affiliated with, endorsed by, or sponsored by Dassault Systèmes or SolidWorks Corporation. SOLIDWORKS® is a registered trademark of Dassault Systèmes SolidWorks Corporation. Users must hold their own valid SolidWorks license.</sub>
