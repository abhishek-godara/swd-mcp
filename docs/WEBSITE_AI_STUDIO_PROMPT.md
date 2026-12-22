# Google AI Studio Prompt — `swd-mcp v3.3.0` Website (Pure Black × Flow × Antigravity)

Copy and paste everything inside the code block below directly into **Google AI Studio** (Build / React + TypeScript + Tailwind CSS app mode) to rebuild **https://swd-mcp.ai.studio** using all real SolidWorks 2026 + Blender Cycles OptiX cinema assets hosted on GitHub.

---

```text
You are rebuilding the static, client-side React + TypeScript + Tailwind CSS companion website for **swd-mcp v3.3.0** (`https://swd-mcp.ai.studio`).

## Visual & Interaction Direction (CRITICAL — match Google Labs / Flow / Antigravity polish)
- **Aesthetic:** Pure `#000000` obsidian void × crisp `#FFFFFF` / `#F8FAFC` typography × **CAD Crimson `#E11D48`** accents (ZERO muddy slate/gray backgrounds, ZERO cyan SaaS templates, ZERO AI-slop clutter).
- **Inspired by:**
  - `antigravity.google`: minimalist hero with glowing/floating centerpiece, scrolling intro frame transitioning from prompt/tool calls into real 3D output, crisp developer ergonomics, minimal copy.
  - `flow.google.com/about`: frosted translucent blurry top navigation (`backdrop-filter: blur(20px)` on `rgba(0,0,0,0.62)` with hairline `rgba(255,255,255,0.08)` border), full-bleed dark video showcase tabs, smooth scroll reveals, tactile hover scale/glow states.
  - OpenAI Voyager trailer: holographic wireframe CAD seamlessly transforming into ray-traced PBR metal via a thin `#E11D48` laser sweep.
- **Typography:** Clean geometric sans (`Inter` / system) + crisp monospace (`JetBrains Mono` / `Cascadia Code` / `Consolas`). Tight negative display tracking (`-0.035em`), generous vertical whitespace.
- **3 Bug Fixes Mandatory (from live site audit):**
  1. Scroll smoothly/instantly to `window.scrollTo(0, 0)` on every route/tab navigation change.
  2. Every image/video card click-to-zoom lightbox MUST actually open an accessible ESC-dismissible full-screen modal.
  3. Never render empty `src=""` on `<img>` or `<video>` tags before scroll — always set real `src` / `poster` URLs immediately.

## Ground-Truth Project Facts (DO NOT invent stars, fake testimonials, benchmarks, or cloud backends)
- Name: `swd-mcp` (SolidWorks MCP Server + Zero-Hardcoding Engineering Skill)
- Version: `3.3.0` | License: `PolyForm-Noncommercial-1.0.0` (free for individuals, students & non-commercial research; no commercial use) | Maintainer: `abhishek-godara`
- GitHub Repo: `https://github.com/abhishek-godara/swd-mcp`
- Official MCP Registry ID: `io.github.abhishek-godara/swd-mcp`
- Authorship note (transparent): Human-architected, AI-assisted, and multi-agent swarm built.
- Primary verified live environment: **SolidWorks 2026 SP0 (`34.0.0` / `34.100.5070`)**, English UI (`en`), **Windows 11 x64**. SolidWorks 2020–2025 & non-English locales are marked **Community Testing Needed**.
- Real exact numbers:
  - Early-bound `.NET 8` STA sidecar (`SwdMcp.DotNetBridge.exe`) referencing **11** installed interop DLLs: `sldworks`, `swconst`, `swcommands`, `cosworks`, `swmotionstudy`, `swdimxpert`, `sw3dprinter`, `SWRoutingLib`, `sldcostingapi`, `dsgnchk`, `sustainability`.
  - **2 Editions** on GitHub Releases:
    - **Local Desktop Edition (`stdio` / `.mcpb`, default):** **54** eager MCP tools, zero open network ports, loopback-only sidecar (`http://127.0.0.1:8788/`).
    - **Remote Web Edition (`--remote-safe` Streamable HTTP, opt-in):** **45** tools (**9** high-risk tools stripped: `run_sw_python`, `gui_click_grounded`, `gui_drag_grounded`, `gui_send_keys`, `gui_capture_window`, `uia_action`, `respond_sw_dialog`, `get_session_telemetry`, `export_feedback_bundle`), mandatory constant-time Bearer token (`401`), strict `Host`/`Origin` allowlists (`403`), `--allowed-dir` folder sandbox, minimal `/healthz`.
  - **248** typed catalog actions across **14** exact workbenches:
    `sketch_2d_3d (37)`, `solid_features (36)`, `assembly_mates (28)`, `surface_and_ref (18)`, `simulation_and_motion (18)`, `equations_parametric (17)`, `document (15)`, `sheet_metal (14)`, `visual_and_analysis (14)`, `drawings_and_gdt (14)`, `configurations_and_props (13)`, `routing_and_addons (12)`, `weldments_and_structure (7)`, `dimxpert_and_quality (5)`.
  - **3,523** reflected `swCommands_e`.
  - **5-Tier Control Ladder:** (1) 248 Typed .NET 8/COM actions, (2) 3,523 `swCommands_e`, (3) Per-Monitor v2 DPI-aware Windows UIA w/ Set-of-Mark (`som_id`), (4) PID-locked Win32 GUI fallback, (5) Guarded `run_sw_python` escape hatch.
  - **Hard Safety Rails:** `1` `SLDWORKS.exe` max, `<= 2` visible tabs, RAM/hang check (`< 2048 MB` free or `>= 85%`), explicit `#32770` dialog inspection/button response, local dated JSONL logs w/ secret redaction (`SWD_LOGGING=0` opt-out).
  - **Flagship Verified UCP204 Run Receipt (real measurements):** `14` unique parts / `28` components, `GetWhatsWrong = 0`, `Dialogs = 0`, housing `127.0 × 69.5 × 38.0 mm`, `8× Ø7.938 mm` balls, native 3D `Metric Die` `M10×1.5` & `M6×1.0` threads, locked-camera visual diff `28,349 px (3.08%)`, overhang steep `16.4%`, housing min wall `2.67 mm`.

## Real Hosted Assets (Use EXACT URLs — raw GitHub CDN, `BASE = https://raw.githubusercontent.com/abhishek-godara/swd-mcp/main/assets`)

### Cinema PBR Videos & 1080p Posters (`assets/cinema/` — Blender 5.3.1 Cycles OptiX from real SW 2026 STLs)
- Hero Auto-Play Loop: `.../assets/cinema/cinema_01_hero_reveal.mp4` (poster: `.../assets/cinema/cinema_poster_hero.png`)
- Voyager Wireframe→PBR Laser Sweep: `.../assets/cinema/cinema_04_wireframe_to_pbr.mp4` (poster: `.../assets/cinema/cinema_poster_voyager_split.png`)
- Macro 3D `M10×1.5` Threads Dolly: `.../assets/cinema/cinema_02_macro_threads.mp4` (poster: `.../assets/cinema/cinema_poster_macro_threads.png`)
- 28-Part Explode Choreography: `.../assets/cinema/cinema_03_explode_choreography.mp4` (poster: `.../assets/cinema/cinema_poster_explode.png`)
- Live Cross-Section Reveal: `.../assets/cinema/cinema_05_section_cut_reveal.mp4` (poster: `.../assets/cinema/cinema_poster_cutaway.png`)
- **Interactive 3D Drag-Orbit Model (`1.25 MB`, zero Draco WASM needed!):** `.../assets/cinema/ucp204_hero.glb` (render via Three.js / `<model-viewer>` with dark studio environment lighting, auto-rotate toggle, camera controls!).
- Brand Logo: `.../assets/swd-mcp-logo.png`

### Agent Workflow Assets (`assets/workflows/`)
- Antigravity-style Intro Video (typing prompt + streaming tool calls → live 3D montage): `.../assets/workflows/workflow_agent_build.mp4`
- Prompt-to-CAD Workspace Still: `.../assets/workflows/workflow_prompt_to_cad.png`
- Surgical Edit + Visual Diff Still: `.../assets/workflows/workflow_surgical_edit.png`
- Verification Receipt Card: `.../assets/workflows/workflow_verify_card.png`

### Real Data Charts (`assets/charts/`)
- 14 Workbenches / 248 Actions Bar Chart: `.../assets/charts/chart_workbench_actions.png`
- 5-Tier Control Ladder: `.../assets/charts/chart_control_ladder.png`
- Local `stdio` vs `--remote-safe` Matrix: `.../assets/charts/chart_editions_security.png`
- Closed-Loop Verification Pipeline: `.../assets/charts/chart_verification_loop.png`

### Client Setup Tutorial Cards & Animated Quickstart (`assets/tutorials/`)
- Animated CLI Quickstart Video: `.../assets/tutorials/tutorial_quickstart.mp4`
- Install & `swd-doctor --json`: `.../assets/tutorials/tutorial_01_install_doctor.png`
- Claude Desktop (Standard & MS Store + `.mcpb`): `.../assets/tutorials/tutorial_02_claude_desktop.png`
- Claude Code CLI: `.../assets/tutorials/tutorial_03_claude_code.png`
- VS Code (`.mcp.json` vs legacy `.vscode\mcp.json` gotcha): `.../assets/tutorials/tutorial_04_vscode.png`
- OpenAI Codex CLI (`config.toml`): `.../assets/tutorials/tutorial_05_codex.png`
- Cursor · Gemini CLI · Antigravity: `.../assets/tutorials/tutorial_06_cursor_gemini_antigravity.png`
- Web ChatGPT & Claude.ai (`--remote-safe` HTTPS): `.../assets/tutorials/tutorial_07_web_chatbots_remote.png`

### Engineering Proof Sheets (`assets/showcase/` — show inside the Proof/Verification tab!)
- `.../assets/showcase/verify_contact_sheet.png`
- `.../assets/showcase/verify_diff.png`
- `.../assets/showcase/dof_wiggle_strip.png`
- `.../assets/showcase/verify_heatmap_overhang.png`
- `.../assets/showcase/verify_heatmap_wall.png`

## Build These 6 Views (Hash-Routed, 100% Static / Client-Side)
1. **`/` — Cinema Landing (Flow / Antigravity rhythm)**
   - Full-bleed pure `#000000` hero with muted auto-looping `cinema_01_hero_reveal.mp4` (`poster=cinema_poster_hero.png`), crisp minimal headline (`"SolidWorks, driven by real engineering truth."`), two pills (`Install in 60s` → `/install`, `Explore 3D` → scrolls to interactive GLB stage).
   - Band 2 — **Interactive 3D Stage:** live drag/orbit `ucp204_hero.glb` viewer (with button toggle to switch between Interactive 3D and the `cinema_04_wireframe_to_pbr.mp4` Voyager sweep!).
   - Band 3 — **Agent Workflow Video:** full-width `workflow_agent_build.mp4` showing live prompt → tool calls → real 3D output.
   - Band 4 — **Flow-style Video Showcase Tabs:** clickable pill tabs (`Wireframe → PBR`, `M10×1.5 Threads`, `28-Part Explode`, `Section A-A`) switching crisp full-width muted auto-looping cinema MP4s.
   - Band 5 — **Minimal Stat Strip:** `11 DLLs` · `54 / 45 Tools` · `248 Actions` · `3,523 swCommands_e` · `SW 2026 Live`.
   - Band 6 — **Safety Rails + Honest Authorship + Engineering Notice** footer.

2. **`/install` — Interactive Setup Hub, 7-Client Tutorials & Config Generator**
   - Edition toggle: **Local Desktop (`stdio` / `.mcpb`, 54 tools)** vs. **Remote Web Chatbot (`--remote-safe`, 45 tools)**.
   - Animated `tutorial_quickstart.mp4` hero card.
   - Filterable **Visual Tutorial Cards** displaying all 7 PNGs (`tutorial_01`–`tutorial_07`) with click-to-zoom lightbox!
   - **Live JSON / TOML Config Generator + Validator** for all 7 clients / 8 config targets (handles Windows `\\` escaping, warns on VS Code `mcpServers` vs `servers` + `"type": "stdio"`, emits Codex TOML `[mcp_servers.swd-mcp]`, outputs `swd-mcp setup --client <id>` command + Copy/Download).

3. **`/architecture` — Charts, 5-Tier Ladder & Dual-Edition Security**
   - Visual gallery of all 4 real charts (`chart_workbench_actions.png`, `chart_control_ladder.png`, `chart_editions_security.png`, `chart_verification_loop.png`) with interactive hover/zoom + interactive expandable workbench list reading the exact 14 counts above.

4. **`/proof` — Real UCP204 Engineering Verification & Surgical Diffs**
   - Pairs `workflow_prompt_to_cad.png`, `workflow_surgical_edit.png`, `workflow_verify_card.png` with the real SolidWorks 2026 Proof Sheets (`verify_contact_sheet.png`, `verify_diff.png`, `dof_wiggle_strip.png`, `verify_heatmap_overhang.png`, `verify_heatmap_wall.png`) — honest disclaimer that wall-thickness gray faces are unmeasured coarse STL samples.

5. **`/gallery` — 10 Learn-by-Inspecting Starter Prompts**
   - Academic Integrity banner + filterable grid of the 10 starter prompts (`Flanged Mounting Bracket`, `Spur Gear Pair`, `Planetary Gearbox`, `Geneva Drive`, `Universal Joint`, `Bench Vise`, `Pillow Block Bearing Housing`, `Slider-Crank`, `Parallel-Jaw Gripper`, `Shaft-Collar Clamp`) with one-click copy + zero hardcoded fastener/clearance numbers.

6. **`/skill` & `/compatibility` — `swd-engineering` Zero-Hardcoding Skill + Compatibility Matrix**
   - Turn-1 Modes A–E, `grill` vs `just-do-it` toggle comparison (explicitly highlighting non-bypassable safety gates), Verified Live (SW 2026 SP0 `en`, Win 11 x64) vs Community Testing Needed (SW 2020–2025, non-English) vs Unsupported (macOS/Linux native COM), plus direct GitHub Compatibility Report issue link.

## Strict Rules
- Zero fake star counts, fake testimonials, server routes, analytics, or external API keys.
- All `<video>` tags must use `autoPlay loop muted playsInline` + real `poster` URLs for instant crisp rendering on desktop and mobile.
- All links/buttons accessible, keyboard ESC closes modals/lightbox, and route changes reset scroll to top.
```
