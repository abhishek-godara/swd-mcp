# Google AI Studio Prompt — `swd-mcp` Companion Website

Copy and paste everything inside the code block below directly into **Google AI Studio** (Build / React + Tailwind app mode) to generate the static, client-side companion website for `swd-mcp v3.2.0`.

---

```text
You are building a sleek, static, client-side React + TypeScript + Tailwind CSS companion website for the source-available project **swd-mcp** (v3.2.0).

## Ground-Truth Project Facts (DO NOT invent stars, fake testimonials, benchmarks, or cloud backends)
- Name: `swd-mcp` (SolidWorks MCP Server + Engineering Skill)
- Version: `3.2.0` | License: `PolyForm-Noncommercial-1.0.0` (free for individuals/students/research, no commercial use) | Maintainer: `abhishek-godara`
- GitHub Repository: `https://github.com/abhishek-godara/sw-cad-ai`
- Official MCP Registry ID: `io.github.abhishek-godara/swd-mcp`
- Manifests in repo: `server.json`, `glama.json`, `mcpb/manifest.json`, `.github/workflows/ci.yml`, `.github/dependabot.yml`, `.github/ISSUE_TEMPLATE/compatibility-report.yml`, `.github/ISSUE_TEMPLATE/bug-report.yml`, `SECURITY.md`, `CONTRIBUTING.md`, `docs/gallery/starter-prompts.md`
- Authorship note (be transparent and proud): Human-architected, AI-assisted, and multi-agent swarm built.
- Primary verified live environment: **SolidWorks 2026 (`34.0.0`)**, English UI (`en`), **Windows 11 x64**. Other versions (2020–2025) and non-English locales are marked **Community Testing Needed**.
- Architecture & numbers (exact — do not alter):
  - Early-bound `.NET 8` STA sidecar (`SwCadAi.DotNetBridge.exe`) referencing **11** installed SolidWorks interop DLLs: `sldworks`, `swconst`, `swcommands`, `cosworks`, `swmotionstudy`, `swdimxpert`, `sw3dprinter`, `SWRoutingLib`, `sldcostingapi`, `dsgnchk`, `sustainability`.
  - Python `3.11+` MCP server over local **`stdio`** (zero open MCP ports; sidecar binds strictly to loopback `http://127.0.0.1:8788/`).
  - **54** eager MCP tools, **248** typed catalog actions across **14** workbenches, **3,523** reflected `swCommands_e`.
  - **5-Tier Control Ladder**:
    1. Typed early-bound `.NET 8` / COM actions (248 catalog actions, 14 workbenches)
    2. All 3,523 reflected SolidWorks menu/toolbar commands (`discover_sw_commands` -> `run_sw_command`)
    3. Per-Monitor v2 DPI-aware Windows UI Automation with Set-of-Mark (`som_id`) targeting
    4. PID-locked, DPI-aware Win32 GUI fallback (`gui_click_grounded`, `gui_drag_grounded`, `gui_send_keys`, `gui_capture_window`)
    5. Guarded COM escape hatch (`run_sw_python`, blocks `Dispatch("SldWorks"`, `DispatchEx(`, `taskkill`, `Stop-Process`)
  - **Option C Visual Perception Pack**: annotated PNG contact sheets, red/green visual diffs, side-by-side comparisons, Set-of-Mark + pixel-grid overlays, pure-NumPy DfAM heatmaps (`overhang`, `wall_thickness`, `clearance`, `combined`), and auto-cleanup of temp exports.
  - **Geometry Truth & Verification**: outward-verified face/bore catalog (`get_geometry_catalog`), pairwise `ClosestDistance` (`measure_pairwise_clearances`), empirical 6-DOF wiggle (`test_dof_wiggle`), `swap_mate_entity_live`, `capture_motion_sweep`, `snapshot_assembly` / `assembly_diff`.
  - **Hard Safety Rails**: `1` `SLDWORKS.exe` max (never spawns hidden duplicates), `<= 2` visible tabs, RAM/hang check (`< 2048 MB` free or `>= 85%` usage warning), explicit `#32770` dialog inspection/button choice, PID-locked Win32/UIA, local dated JSONL logs with secret redaction (`SWD_LOGGING=0` opt-out), read-only `swd-doctor --json`.
  - **Portable Skill (`swd-engineering`)**: zero hardcoded part recipes/fastener sizes/clearances/printer tables. Turn-1 Mode Classifier (**Modes A–E**: A Takeover, B Fresh Blank-Sheet, C Hybrid Frozen Anchor, D Reverse-Engineer/Rebuild, E Audit-Only), Execution Toggle (`grill` vs `just-do-it`), Physical Feasibility Gate (permission to say NO), batched web/Deep-Research routing, Assembly State Ledger.
- CLI commands:
  - `swd-mcp doctor [--json]` (or `swd-doctor [--json]`) — read-only preflight, zero SolidWorks launch
  - `swd-mcp setup --client <target>` — writes client config with timestamped `.bak` backups
  - `swd-mcp selftest [--json]` — deterministic offline checks
  - `swd-mcp serve` — launches local `stdio` MCP server
  - Single-command Windows installer: `install.ps1` (never kills/spawns SolidWorks; honest about unsigned local `.exe` SmartScreen warning)
- Exact 7 MCP Clients (8 config targets — highlight the VS Code key quirk and Codex TOML!):
  1. **Claude Desktop**: `%APPDATA%\Claude\claude_desktop_config.json` AND Microsoft Store `%LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude\claude_desktop_config.json` (`mcpServers`)
  2. **Claude Code**: `%USERPROFILE%\.claude.json` (`mcpServers`)
  3. **Cursor**: `%USERPROFILE%\.cursor\mcp.json` (`mcpServers`)
  4. **VS Code (portable)** + **VS Code (legacy)**: workspace `.mcp.json` (`mcpServers`) vs legacy `.vscode\mcp.json` (**uses `servers` key + `"type": "stdio"`!**)
  5. **Gemini CLI**: `%USERPROFILE%\.gemini\settings.json` (`mcpServers`)
  6. **Antigravity**: `%USERPROFILE%\.gemini\config\mcp_config.json` (`mcpServers`)
  7. **Codex CLI**: `%USERPROFILE%\.codex\config.toml` (`[mcp_servers.swd-mcp]` TOML block)
- 10 Learn-by-Inspecting Starter Prompts:
  1. Flanged Mounting Bracket (`flanged-mounting-bracket`)
  2. Spur Gear Pair (`spur-gear-pair`)
  3. Planetary Gearbox (`planetary-gearbox`)
  4. Geneva Drive Mechanism (`geneva-drive`)
  5. Universal Joint (`universal-joint`)
  6. Bench Vise (`bench-vise`)
  7. Pillow Block Bearing Housing (`pillow-block-housing`)
  8. Slider-Crank Mechanism (`slider-crank`)
  9. Parallel-Jaw Robotic Gripper (`parallel-jaw-gripper`)
  10. Adjustable Shaft-Collar Clamp (`shaft-collar-clamp`)

## Visual Design Direction
- Sleek, high-craft dark-engineering aesthetic (deep slate `#0B1120` / `#0F172A`, blueprint grid micro-pattern, hairline borders `#1E293B`, crisp cyan/teal accents `#38BDF8` / `#2DD4BF`, amber warnings `#F59E0B`, clean sans + monospace code font stacks).
- Crisp, technical, zero hype, zero emoji spam, zero corporate marketing fluff.
- Fully responsive desktop/tablet/mobile layout with clean client-side navigation (React Router / hash router so static hosting works out of the box) and a subtle top disclaimer banner: *"Engineering Notice: Decision support only — requires licensed PE verification. Runs locally on Windows x64 via stdio."*
- Footer links to exact GitHub URLs: Repo, `SECURITY.md`, `CONTRIBUTING.md`, `server.json`, Compatibility Report Issue Template, PolyForm Noncommercial 1.0.0 License.

## Build These 6 Views (All 100% Static / Client-Side)

1. **`/` — Overview / Landing**
   - Hero section featuring `swd-mcp`, tagline *"Early-Bound .NET 8 SolidWorks MCP Server + Zero-Hardcoding Engineering Skill"*, primary CTAs (`Install Locally` -> `/install`, `Explore 10 Study Prompts` -> `/gallery`), and repo link.
   - Stat strip: `11 Interop DLLs` · `54 Eager Tools` · `248 Catalog Actions` · `3,523 swCommands_e` · `SW 2026 Verified Live` · `Local stdio · Noncommercial`.
   - 4-card Safety Rails strip (`1 SLDWORKS.exe`, `<= 2 Visible Tabs`, `RAM · Hang · Dialogs`, `Snapshot · Diff · Redacted Logs`).
   - Honest "Tested vs. Community-Needed" snapshot + Transparent Authorship badge (human-architected, AI-assisted & multi-agent swarm built).

2. **`/install` — Interactive Local Install & 7-Client Config Generator**
   - Client-side **JSON / TOML Config Generator** with inputs for:
     - Target client selector (all 7 clients, including a toggle between VS Code portable `.mcp.json` using `mcpServers` and legacy `.vscode\mcp.json` using `servers` + `"type": "stdio"`).
     - Windows repo/install path (properly JSON-escaped backslashes `\\`, plus forward-slash warning!).
     - Python executable path (e.g. `C:\Users\You\AppData\Local\swd-mcp\.venv\Scripts\python.exe`).
     - Toggles for `SW_CAD_AI_BACKEND` (`dotnet` / `python`), `SW_CAD_AI_AUTO_START_DOTNET` (`1` / `0`), `SWD_LOGGING` (`1` / `0`), and optional `SWD_LOG_DIR`.
   - Live client-side **Config Validator**: paste any JSON snippet (or Codex TOML block) to validate syntax, catch unescaped Windows backslashes, catch the VS Code `mcpServers` vs `servers` mismatch, and verify `stdio` transport keys. Show exact target file path + Copy / Download buttons + equivalent `swd-mcp setup --client ...` CLI command.
   - Prominent **Local `stdio` Security Card**: clearly explain zero open ports, loopback-only sidecar (`127.0.0.1:8788`), why tunneling local SolidWorks COM / UIA / `run_sw_python` over public HTTP turns prompt injection into workstation RCE (CVE-2025-49596 class risk), and the unsigned local `.exe` SmartScreen note. Link to `SECURITY.md`.
   - Step-by-step `install.ps1` + `swd-doctor --json` + `.mcpb` desktop extension notes.

3. **`/gallery` & `/gallery/[slug]` — Ethical "Learn-by-Inspecting" Prompt Gallery**
   - Academic Integrity Banner at top (learn by inspecting feature trees, rollback bar, and DOF wiggle — do not submit AI CAD as graded coursework).
   - Filterable grid of all **10 starter prompts** (`All`, `CSWA/CSWP Parts`, `Gears & Indexing`, `Linkages & Clamps`).
   - Each **`/gallery/[slug]`** detail view includes:
     - Academic Integrity framing callout.
     - Copy-Paste Prompt box with one-click Copy (note: zero hardcoded fastener/clearance numbers so it triggers `swd-engineering`'s Grill-First gate!).
     - Interactive **Before / After Visual Slider** (build a clean SVG/canvas schematic comparison demonstrating concept diff — e.g., before vs. after geometry shift / visual diff highlight / overhang check — clearly labeled as an illustrative schematic preview, NOT a fake SolidWorks screenshot).
     - Interactive **Feature Tree Study Guide Checklist** (client-side checkboxes persisted only in React state or localStorage).
     - **Break-and-Modify Lab Challenge** card.
     - Link back to `docs/gallery/starter-prompts.md` on GitHub.

4. **`/architecture` — System Architecture & 5-Tier Control Ladder**
   - Clean interactive diagram (SVG/Tailwind components) showing AI Clients + `swd-engineering` -> Python MCP Server (54 tools, Option C perception, local JSONL logs) -> 5-Tier Control Ladder -> SolidWorks 2026 (`11` interop DLLs) -> closed-loop return arrows (`ClosestDistance`, 6-DOF wiggle, contact sheets, visual diff, `assembly_diff`).
   - Expandable cards for all **14 workbenches** (`document`, `sketch_2d_3d`, `solid_features`, `surface_and_ref`, `equations_parametric`, `sheet_metal`, `assembly_mates`, `visual_and_analysis`, `drawings_and_gdt`, `weldments_and_structure`, `configurations_and_props`, `simulation_and_motion`, `dimxpert_and_quality`, `routing_and_addons`) and all **11 interop DLLs**.
   - Transparent Offline CI vs. Live SolidWorks Verification breakdown (link `.github/workflows/ci.yml`).

5. **`/compatibility` — Compatibility Matrix & Honest Limitations**
   - Clean table clearly distinguishing:
     - **Verified Live**: SolidWorks 2026 (`34.0.0`), English (`en`), Windows 11 x64, `.NET 8` STA sidecar + 11 interop DLLs.
     - **Community Testing Needed**: SolidWorks 2020–2025, non-English UI locales (`de`, `fr`, `es`, `zh`, `ja`), Microsoft Store Claude Desktop path variations, non-tested client setups.
     - **Unsupported / Out of Scope**: macOS/Linux native SolidWorks COM, public HTTP/cloud tunneling, headless batch SolidWorks server licensing.
   - Known limitations list (unsigned local `.exe`, plane names vary by UI locale, GitHub Actions does not run live SolidWorks, `run_sw_python` requires user caution).
   - Direct CTA button to open the **Compatibility Report** GitHub Issue Template (`https://github.com/abhishek-godara/sw-cad-ai/issues/new?template=compatibility-report.yml`) with reminder to attach redacted `swd-doctor --json`.

6. **`/skill` — `swd-engineering` Portable Zero-Hardcoding Skill**
   - Explain the **Zero-Hardcoding Core Law** (no embedded fastener tables, clearance numbers, bearing recipes, or printer presets).
   - Interactive **Turn-1 Mode Classifier** table (`Modes A–E`: Existing Takeover, Fresh Blank-Sheet, Hybrid Frozen Anchor, Reverse-Engineer/Rebuild, Audit-Only).
   - Side-by-side comparison of **`grill` (default)** vs. **`just-do-it`** toggles — explicitly showing which safety gates can NEVER be bypassed (Physical Feasibility Gate, `1` `SLDWORKS.exe`, `<= 2` visible tabs, RAM floor, destructive-action guardrails).
   - Visual flow of **Assembly State Ledger** & batched research routing + copyable install snippet (`swd-mcp setup --install-skill`).

## Strict Output Rules
- Pure client-side React + TypeScript + Tailwind CSS (zero server routes, zero API keys, zero analytics/trackers).
- All JSON/TOML escaping and validation logic must work accurately for Windows paths (e.g., `C:\Users\Alex\...` -> `C:\\Users\\Alex\\...` in JSON).
- Never claim SolidWorks 2020–2025 or non-English locales are verified; never fabricate screenshots, star counts, or benchmarks.
- Structure code cleanly into reusable components (`src/components/`, `src/pages/`, `src/data/prompts.ts`, `src/lib/configGenerator.ts`) and keep copy crisp and scannable.
```
