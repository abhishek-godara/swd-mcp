<!-- mcp-name: io.github.abhishek-godara/swd-mcp -->
<p align="center">
  <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/swd-mcp-hero-v2.png" alt="swd-mcp — SolidWorks MCP Server · Verified CAD Truth" width="100%" />
</p>

<p align="center">
  <a href="https://swd-mcp.abhishek-godara.workers.dev"><img src="https://img.shields.io/badge/website-swd--mcp.workers.dev-be123c.svg?style=flat-square" alt="Live Website and OAuth Relay" /></a>
  <a href="https://pypi.org/project/swd-mcp/"><img src="https://img.shields.io/pypi/v/swd-mcp?style=flat-square&color=0369a1&label=PyPI" alt="PyPI swd-mcp" /></a>
  <a href="https://registry.modelcontextprotocol.io/v0.1/servers?search=swd-mcp"><img src="https://img.shields.io/badge/MCP%20Registry-active-15803d.svg?style=flat-square" alt="Official MCP Registry active" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-PolyForm%20NC%201.0-0369a1.svg?style=flat-square" alt="PolyForm Noncommercial 1.0.0" /></a>
  <a href="./.github/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-Offline%20Green-15803d.svg?style=flat-square" alt="Offline CI and .NET 8 Build" /></a>
  <a href="#verified-vs-unverified"><img src="https://img.shields.io/badge/SW%202026-Verified%20Live-15803d.svg?style=flat-square" alt="SolidWorks 2026 Verified Live" /></a>
  <a href="./docs/REMOTE_WEB_CHATBOT_SETUP.md"><img src="https://img.shields.io/badge/mode-stdio%20%7C%20OAuth%202.0%20relay-b45309.svg?style=flat-square" alt="Local stdio default or OAuth 2.0 web relay" /></a>
</p>

**`swd-mcp` (`v3.3`)** is a source-available (**PolyForm Noncommercial 1.0.0** — free for individuals, students, hobbyists, and non-commercial research) SolidWorks MCP server pairing an **early-bound `.NET 8` STA sidecar** (referencing all **11** installed SolidWorks interop DLLs) with **closed-loop visual, geometric, and DOF verification**, hard session safety rails, and an **OAuth 2.0 + PKCE outbound relay** for **ChatGPT (Free+), Claude.ai (Free+), and Gemini Web (Pro+)**. Set up locally or connect web chatbots at [**`swd-mcp.abhishek-godara.workers.dev`**](https://swd-mcp.abhishek-godara.workers.dev).

> **Engineering Notice:** Solver outputs, heatmaps, and calculation receipts are **decision support only** — critical, load-bearing, or safety-relevant designs require review by a qualified/licensed engineer.

---

## Why `swd-mcp` Exists

Most SolidWorks MCP servers rely on late-bound `pywin32` and dump 150–196 flat tools into an AI client's context window with no empirical verification loop. `swd-mcp` takes a different architecture:

1. **Compile-Time Early Binding & Progressive Tool Surface:** A dedicated `.NET 8` x64 STA sidecar (`IOleMessageFilter` + Win32 dialog watchdog) references all **11** installed SolidWorks interop assemblies (`sldworks`, `swconst`, `swcommands`, `cosworks`, `swmotionstudy`, `swdimxpert`, `sw3dprinter`, `SWRoutingLib`, `sldcostingapi`, `dsgnchk`, `sustainability`). The MCP server exposes **54 eager Tier-1 tools** backed by **248 typed catalog actions across 14 workbenches** and **3,523 reflected `swCommands_e`** — keeping context lean while retaining full desktop reach.
2. **Closed-Loop Truth Instead of Blind Guessing:** After edits, agents verify geometry deterministically via outward-verified face/bore catalogs, pairwise `ClosestDistance` clearance checks, empirical `±X/±Y/±Z/±R` **DOF wiggle** probes, motion sweeps, visual red/green diffs, and pure-NumPy overhang/wall-thickness heatmaps — never eyeballing millimeters from raw screenshots.
3. **Hard Runtime Guardrails:** Enforces `1` `SLDWORKS.exe`, `<= 2` visible tabs, RAM/hang checks, explicit dialog-button selection, PID-locked DPI-aware Set-of-Mark UIA (`som_id`), `snapshot_assembly`/`assembly_diff` checkpoints, and local secret-redacted JSONL logging.

<p align="center">
  <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/swd-mcp-architecture.svg" alt="swd-mcp architecture diagram showing clients, 5-tier control ladder, .NET 8 STA sidecar, 11 interop DLLs, and closed-loop verification" width="100%" />
</p>

---

## Tool Profiles (Cut Schema Token Overhead by 77.8%)

Smaller and faster models can pass `--profile core` (or `SWD_TOOLSET=core`) to keep context lean while keeping access to **all 248 typed SolidWorks actions** through `discover_solidworks_actions`, `execute_solidworks_action`, and `execute_solidworks_batch`:

| Profile | Command / Env | Tools | Measured JSON Schema | Est. Tokens (`chars / 4`) | Best For |
| --- | --- | :---: | :---: | :---: | --- |
| **`core`** | `swd-mcp serve --profile core` | **14** | `12,471` bytes | **~3,118** (**-77.8%**) | Fast / small models, low token burn |
| **`read-only`** | `swd-mcp serve --profile read-only` | **27** | `26,583` bytes | **~6,646** (-52.6%) | Safe audits, inspection, DFM checks |
| **`full`** *(default)* | `swd-mcp serve --profile full` | **54** | `56,115` bytes | **~14,029** | Frontier models, local full-desktop CAD |

*Measured directly from `create_server(toolset=...).list_tools()` (`tests/test_tool_profiles.py`).*

### Best For vs Not Ideal For (Honest Scope)

| Best For | Not Ideal For |
| --- | --- |
| Parametric edits, dimensions, equations, configurations, and BOM/drawing/STEP/DXF/PDF exports | Freeform artistic sculpting or unguided 100-step sketch-by-sketch clicking |
| Atomic multi-step CAD edits (`execute_solidworks_batch`) with `GetWhatsWrong` + `EditUndo2` rollback | Unattended production manufacturing release without licensed engineer review |
| Closed-loop QA: clearances (`ClosestDistance`), DOF wiggle checks, DfAM overhang/wall heatmaps, visual diffs | Complex organic multi-body geometry directly via MCP calls (generate via `build123d` / STEP import instead) |

See committed sample artifacts in [`samples/`](./samples/) (`clean_bracket_assembly.step`, `flawed_bracket_assembly.step`, `flawed_audit_report.md`, `build_fourbar_live.py`).

### Independent Project & Binary Verification (Free Trust Controls)

`swd-mcp` is an **independent, community-maintained, source-available project** (PolyForm Noncommercial 1.0.0 — no enterprise vendor SLA). Until Authenticode code signing (e.g., SignPath Foundation for OSS) is active, Windows SmartScreen may warn on unsigned `.exe` downloads. Free verification options:

- **Verify SHA-256:** Compare downloads against [`SHA256SUMS.txt`](https://swd-mcp.abhishek-godara.workers.dev/downloads/SHA256SUMS.txt) (`Get-FileHash SwdMcp.Launcher.exe -Algorithm SHA256`).
- **GitHub Actions CI build provenance:** [`.github/workflows/build-launcher.yml`](./.github/workflows/build-launcher.yml) compiles `SwdMcp.Launcher.exe` from public source on `windows-latest` with `actions/attest-build-provenance@v2` (`gh attestation verify SwdMcp.Launcher.exe --owner abhishek-godara`).
- **Run from source (zero `.exe` download):** Use [`install.ps1`](./install.ps1) or `pip install "swd-mcp[cad,remote]"` to inspect every line locally.

---

## Visual Perception & Geometry Truth

`swd-mcp` ships built-in visual perception helpers (`swd_mcp.perception`) so both human reviewers and multimodal AI clients can inspect manufacturability, UI targets, and geometry deltas in a single glance:

<table width="100%">
  <tr>
    <td width="50%" align="center">
      <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/samples/heatmap_overhang.png" alt="Real SolidWorks 2026 Bracket.stl overhang heatmap" width="100%" /><br />
      <strong>Overhang Heatmap</strong><br />
      <sub>Real <code>Bracket.stl</code> (<code>steep=27.4%</code>, <code>max=90°</code>, <code>unsupported=5.75%</code>)</sub>
    </td>
    <td width="50%" align="center">
      <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/samples/heatmap_wall_thickness.png" alt="Real SolidWorks 2026 Bracket.stl wall-thickness heatmap" width="100%" /><br />
      <strong>Wall-Thickness Heatmap</strong><br />
      <sub>Real <code>Bracket.stl</code> (<code>min=1.60 mm</code> red pockets vs <code>med=8.00 mm</code>)</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/samples/visual_diff_sample.png" alt="Real SolidWorks 2026 before/after visual diff" width="100%" /><br />
      <strong>Before/After Visual Diff</strong><br />
      <sub><code>Distance1</code> <code>0 → 14 mm</code> (<code>14,654 px</code> / <code>2.29%</code>, shaft-only bbox)</sub>
    </td>
    <td width="50%" align="center">
      <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/samples/som_grid_sample.png" alt="Real SolidWorks 2026 Set-of-Mark and coordinate grid capture" width="100%" /><br />
      <strong>Set-of-Mark + Coordinate Grid</strong><br />
      <sub>Live SW 2026 <code>BracketAssembly</code> (<code>dpi=96</code>, <code>8</code> <code>som_id</code> targets)</sub>
    </td>
  </tr>
</table>

<p align="center">
  <sub><strong>Live capture note:</strong> All four images above were generated directly from a live <strong>SolidWorks 2026 (<code>34.0.0</code>)</strong> session driving <code>Bracket.SLDPRT</code> (<code>80×50×46 mm</code>, <code>Ø20</code> bore, 4×<code>Ø6.6</code> holes, 2×<code>1.6 mm</code> pockets) and <code>Shaft.SLDPRT</code> (<code>Ø19.5×46</code> journal, <code>Ø24×6</code> shoulder) inside <code>BracketAssembly.SLDASM</code> — zero synthetic mockups. Slate-gray triangles in the wall-thickness view reflect STL fan faces left unmeasured at default <code>max_samples=600</code> (out of <code>918</code> triangles).</sub>
</p>

### Live SolidWorks 2026 (`34.0.0`) Verification Snapshot

| Check | Live Result (Release `.NET 8` Sidecar, Windows 11 x64, EN) |
| --- | --- |
| `BracketAssembly` mates & health | **PASS** — `Concentric1` + `Distance1`, **`GetWhatsWrong=0`** |
| Pairwise clearance (`ClosestDistance`) | **PASS** — `0.0 mm` flush seat → **`1.0 mm`** (`tight`) at `Distance1=14 mm` |
| Empirical DOF wiggle (`Shaft-1`) | **PASS** — `dof_count=1`, **`free_dofs=['Ry']`**, locked `['X','Y','Z','Rx','Rz']`, restored |
| `gui_capture_window` (`BitBlt` + SoM) | **PASS** — `1568×1032`, `mean_rgb=203.31`, **`pct_gt_8=99.644%`**, `dpi_awareness=per_monitor_v2` |
| `render_dfam_heatmap` (`Bracket.stl`) | **PASS** — `min_wall=1.60 mm` (600/600 hits), `med=8.00 mm`, `steep=27.4%` (`918` tris) |
| BOM-free `.meta.json` & `#32770` filter | **PASS** — strict UTF-8 (`has_bom=false`), `spurious_count=0` |

---

## Safety Rails & Security Model

<p align="center">
  <img src="https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets/swd-mcp-safety-rails.svg" alt="swd-mcp safety rails: 1 SLDWORKS.exe, <=2 visible tabs, RAM/hang/dialog gates, and snapshot/diff/redacted logs" width="100%" />
</p>

- **1 `SLDWORKS.exe` maximum:** Always binds to your running SolidWorks instance; never spawns zombie background processes and blocks raw `win32com.client.Dispatch` in `run_sw_python`.
- **`<= 2` visible document tabs:** Caps transient helper tabs so RAM stays predictable and active-document targeting does not drift onto stray `Assem1` tabs.
- **RAM, hang & dialog gates:** `get_sw_health_and_memory` warns below `2048 MB` free RAM or `>= 85%` host usage and checks hung state; `list_sw_dialogs` / `respond_sw_dialog` require explicit button choices rather than blind auto-dismissal.
- **Checkpoints & rollback:** `create_working_copy`, `snapshot_assembly`, and `assembly_diff` track `Transform2` and mate deltas; `execute_solidworks_action` inspects `GetWhatsWrong` and rolls back via `EditUndo2` on failure.
- **Local redacted telemetry (opt-out):** Tool calls are written locally to `~/.swd_mcp/logs/sessions/<YYYY-MM-DD>/<session_id>.jsonl` with secret redaction. Override the path with `SWD_LOG_DIR`, or disable completely with `SWD_LOGGING=0`.

> [!WARNING]
> **Never Expose Unguarded Local `stdio` Over Public HTTP**
>
> Full desktop `swd-mcp` includes `run_sw_python`, Win32 GUI control, and file export — exposing an unguarded tunnel turns prompt injection or DNS rebinding (**CVE-2025-49596** class) into workstation RCE. Use **local `stdio`** for desktop clients, or use the separate hardened [**`--remote-safe` HTTP edition (`v3.3`)**](./docs/REMOTE_WEB_CHATBOT_SETUP.md) for web chatbots (strips 9 high-risk tools, enforces bearer auth + `Host`/`Origin` allowlists + `--allowed-dir` sandbox). Read the full threat model in [**`SECURITY.md`**](./SECURITY.md).

---

## 60-Second Windows Install (Two Editions — Pick What You Need)

| Edition | Best For | Release Artifact / Command |
| --- | --- | --- |
| **Local Desktop (`stdio` / `.mcpb`)** | Antigravity, Claude Desktop, Claude Code, Cursor, VS Code, Gemini CLI, Codex *(default — full 54 tools, zero open ports)* | `swd-mcp-v3.3-desktop-win-x64.mcpb` or `install.ps1` |
| **Remote / Web Chatbot (`OAuth 2.0` relay / `--remote-safe`)** | Web ChatGPT (Free+), Claude.ai (Free+), Gemini Web (Pro+), mobile, or another laptop *(no `run_sw_python` or raw GUI, OAuth 2.0 + PKCE, zero open router ports, `--allowed-dir` sandbox)* | `swd-mcp connect --relay https://swd-mcp.abhishek-godara.workers.dev --token <TOKEN> --allowed-dir <CAD_DIR>` — [**Live Setup**](https://swd-mcp.abhishek-godara.workers.dev/#/install?mode=web) · [**Docs**](./docs/REMOTE_WEB_CHATBOT_SETUP.md) |

Build both release artifacts locally via [`scripts/publish_releases.ps1`](./scripts/publish_releases.ps1).

**Prerequisites:** Windows 10/11 x64, a licensed desktop install of SolidWorks (verified on 2026), Python 3.11+ (or `uv`), and optionally the `.NET 8` SDK if building the sidecar locally.

### Option A: One-Line Installer (`install.ps1`)

Open PowerShell and run (preview first with `-DryRun` if you prefer inspecting [`install.ps1`](./install.ps1)):

```powershell
irm https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/install.ps1 | iex
```

From a local clone you can pass flags explicitly:

```powershell
.\install.ps1 -InstallSkill -Clients claude-desktop,cursor
```

### Option B: Claude Desktop `.mcpb` Drag-and-Drop

For non-coders using Claude Desktop on Windows: download the latest `.mcpb` bundle from [**GitHub Releases**](https://github.com/abhishek-godara/swd-mcp/releases) (packaged via [`scripts/publish_sidecar.ps1`](./scripts/publish_sidecar.ps1) and [`mcpb/manifest.json`](./mcpb/manifest.json)) and drag it into Claude Desktop Extensions.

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

### Option D: PyPI (`pip` / `uvx`) & Antigravity Plugin

Install the Python MCP server directly from [**PyPI (`swd-mcp`)**](https://pypi.org/project/swd-mcp/) (also listed on the [**Official MCP Registry**](https://registry.modelcontextprotocol.io/v0.1/servers?search=swd-mcp) as `io.github.abhishek-godara/swd-mcp`), or install the companion `swd-engineering` skill bundle in Google Antigravity:

```powershell
pip install swd-mcp                          # local stdio server
pip install "swd-mcp[remote]"                # adds websockets for OAuth 2.0 web relay
agy plugin install github:abhishek-godara/swd-mcp
```

<details>
<summary><strong>Manual developer install & .NET 8 sidecar build</strong></summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,cad]"
.\.venv\Scripts\pytest.exe -v

# Build the early-bound .NET 8 sidecar (requires SolidWorks API redist DLLs)
dotnet build dotnet/SwdMcp.DotNetBridge/SwdMcp.DotNetBridge.csproj -c Release
$env:SW_CAD_AI_BACKEND = "dotnet"
swd-mcp serve
```

Registry & packaging manifests live at [`server.json`](./server.json), [`glama.json`](./glama.json), [`plugin.json`](./plugin.json), and [`mcpb/manifest.json`](./mcpb/manifest.json).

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
| Web ChatGPT / Claude.ai / mobile (`--remote-safe` HTTP) | **Opt-In / Offline Tested** | Separate edition (`--transport http --remote-safe --allowed-dir ...`): strips `run_sw_python`/raw GUI, enforces bearer auth + `Host`/`Origin` allowlist + folder sandbox (see [`docs/REMOTE_WEB_CHATBOT_SETUP.md`](./docs/REMOTE_WEB_CHATBOT_SETUP.md)) |
| macOS / Linux | **Unsupported** | SolidWorks COM is Windows-only (offline Python intent/solver/STEP tools can still be inspected separately) |

---

## Fair Ecosystem Comparison

Every project below has real strengths and serves slightly different needs. Data reflects public GitHub documentation and snapshots as of December 2026:

| Project | Stack / License | Tool Surface | Status & Highlights |
| --- | --- | --- | --- |
| **`swd-mcp`** *(this repo)* | `.NET 8` STA (11 DLLs) + Python · **PolyForm NC 1.0** | 54 eager (`45` remote-safe) + 248 actions + 3,523 `swCommands_e` | SW 2026 live-verified; heatmaps, diffs, DOF wiggle, safety rails, redacted logs |
| [`wzyn20051216/solidworks-automation-skill`](https://github.com/wzyn20051216/solidworks-automation-skill) | Python COM / .NET + Skill | Skill-guided routines | Broad CAD skill suite (incl. AutoCAD) w/ capability gating |
| [`eyfel/mcp-server-solidworks`](https://github.com/eyfel/mcp-server-solidworks) | Python wrapper · AGPL-3.0 | Earlier flagship MCP | **Archived Dec 2, 2026**; moved to closed beta |
| [`vespo92/SolidworksMCP-TS`](https://github.com/vespo92/SolidworksMCP-TS) | TypeScript COM + VBA macros | Hybrid COM + macros | Good fit for Node.js/TS teams |
| [`andrewbartels1/SolidworksMCP-python`](https://github.com/andrewbartels1/SolidworksMCP-python) | Python `pywin32` (late-bound) | ~150+ flat tools | Strong `uvx selftest` / `install.ps1` onboarding |
| [`hjbaard/SolidWorks-MCP`](https://github.com/hjbaard/SolidWorks-MCP) | Python `pywin32` · MIT | Parametric modeling tools | Lightweight MIT starting point |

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

---

## Contributing & License

Contributions are welcome — see [**`CONTRIBUTING.md`**](./CONTRIBUTING.md), browse [**`good-first-issue`**](https://github.com/abhishek-godara/swd-mcp/labels/good-first-issue) (localized plane-name maps, catalog parity tests, SW 2022–2025 verification), and submit environment results via the [**in-site Compatibility Report form**](https://swd-mcp.abhishek-godara.workers.dev/#/compatibility) (or [**GitHub template**](./.github/ISSUE_TEMPLATE/compatibility-report.yml)) and bugs via [**Bug Report**](./.github/ISSUE_TEMPLATE/bug-report.yml). Security issues should follow [**`SECURITY.md`**](./SECURITY.md).

Released under the [**PolyForm Noncommercial License 1.0.0**](./LICENSE) — free for individual, student, hobbyist, and non-commercial research use. Commercial / workplace licenses are available upon request from the maintainer (`abhishekgodara611@gmail.com`).

<sub><strong>Non-Affiliation Disclaimer:</strong> <code>swd-mcp</code> is an independent source-available project and is not affiliated with, endorsed by, or sponsored by Dassault Systèmes or SolidWorks Corporation. SOLIDWORKS® is a registered trademark of Dassault Systèmes SolidWorks Corporation. Users must hold their own valid SolidWorks license.</sub>
