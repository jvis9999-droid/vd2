# Production Rules — vidrush documentary ("Extreme Logistics & Engineering Documentary")

## STRICT RULE 1 — 100% CLOUD RENDER (NEVER render locally)
**Never run `npx remotion render` or local FFmpeg video encoding on this laptop. Zero laptop heat and CPU load.**
- All video rendering MUST happen 100% in the cloud via GitHub Actions (`.github/workflows/render.yml`).
- Renders are triggered by `workflow_dispatch` with a compressed manifest — never by a local render or by pushing `project/manifest.json` (it is gitignored/untracked).
- Locally, only lightweight syntax/bundle checks are allowed: `npx remotion bundle` (or TypeScript checks).
- The rendered `.mp4` lands in `./out/` after download.

## STRICT RULE 2 — LOW-TOKEN JSON WORKFLOW
- All videos are edited exclusively via `project/manifest.json` and modular templates in `src/templates/` (and `remotion-template/src/` for the frozen engine).
- NEVER write or edit React/TSX files unless explicitly asked to upgrade templates.
- `project/manifest.json` is the single source of truth for every scene (titles, subtitles, stats, media, templates, accents).
- `project/manifest.json` is gitignored and untracked (kept private). It is passed to the cloud run as a gzip+base64 `manifest_gz_b64` dispatch input — never committed, never in public history.
- The remotion engine (`remotion-template/`) is treated as a frozen, finished engine — no `.tsx` edits during production.

## STRICT RULE 3 — 3-STAGE CLOUD RENDER (PREPARE → RENDER → MERGE)

All rendering is 100% cloud via GitHub Actions (`.github/workflows/render.yml`), split into **three mandatory stages** — never a single runner doing everything:

- **`prepare` (1 runner):** `npm ci`, TTS audio generation, and media prep run **once**, then upload a single `prepared-bundle` artifact (`public/` with synced manifest + media + assets).
- **`render` (2-worker matrix: chunks `[0, 1]`):** each worker downloads the prepared bundle and renders its `--frames` slice in parallel (`--concurrency=2`), uploading `chunk-0..1.mp4`. Kept at 2 workers so 8 concurrent repos stay under GitHub's 20-job concurrency limit.
- **`merge` (1 runner, runs after render):** stitches `chunk_*.mp4` via `ffmpeg -f concat -c copy`, muxes narration audio, generates `qa_grid.jpg` from the `_poster.jpg` thumbnails, and uploads `DRAFT_360p` / `DRAFT_1080p`, `qa_grid`, `THUMBNAIL`, `ATTRIBUTION` with `retention-days: 7`.

Rendering controls (`workflow_dispatch` input `quality`, default `360p`):
- Default **360p draft** (`--width 640 --height 360 --fps 15 --crf=30 --preset=ultrafast`) — `DRAFT_360p.mp4` + `qa_grid.jpg`.
- Full **1080p / 30 fps** (`--width 1920 --height 1080 --fps 30 --crf=18 --preset=slow`) via `-f quality=1080p` — `DRAFT_1080p.mp4`.
- `concurrency: { group: render-${{ github.ref }}, cancel-in-progress: true }` — any superseded run cancels immediately.
- `actions/cache@v4` restores `~/.npm` and Remotion's Chromium binary (`~/.cache/puppeteer`, `~/.cache/remotion`) keyed on `package-lock.json`, so builds start in ~20 seconds.
- `actions/upload-artifact` uses `retention-days: 7` on all uploads; remote artifacts are deleted after download to keep Actions storage ~0 MB.
- The manifest is decoded **in memory with `set +x`** (never printed in public logs) and never stored in git.

**Never revert to single-runner or duplicate-setup workflows:** every render must use the prepare → render(2) → merge split. `./out/` and `reference/` are gitignored — downloaded artifacts are never pushed back to GitHub.

## STRICT RULE 4 — MANDATORY WATCH, DOWNLOAD & CLICKABLE LINKS (every render)

Whenever you dispatch a GitHub Actions render, you MUST:

0. **Load GH_TOKEN** before every `gh` call: set `$env:GH_TOKEN` from `C:\Users\iskan\.config\opencode\.env` (`GH_TOKEN=...`), falling back to extracting the `ghp_` token from `git remote -v`. Never run `gh` unauthenticated.
1. **Wait for completion:** run a single blocking `gh run watch <run-id> --exit-status` (15-minute shell timeout) — never open GitHub in a browser, never poll in a loop. Prefer `.\scripts\watch_render3.ps1 <run-id> [<project-slug>]`.
2. **Download all artifacts:** `gh run download <run-id> -D ./out/<project-slug>/ --clobber` (e.g. `./out/rdj-malibu-dome/`), then move any stale root-level files (`DRAFT_360p.mp4`, `qa_grid.jpg`, `THUMBNAIL.png`, `ATTRIBUTION.txt`) into `out/<project-slug>/` (overwriting stale files).
3. **Print clickable links** for `DRAFT_360p.mp4` (or `FINAL_1080p.mp4`) and `qa_grid.jpg` as markdown, pointing into `out/<project-slug>/`:
   - `[DRAFT_360p.mp4](file:///D:/vidrush%20documentary/out/rdj-malibu-dome/DRAFT_360p.mp4)`
   - `[qa_grid.jpg](file:///D:/vidrush%20documentary/out/rdj-malibu-dome/qa_grid.jpg)`
4. **Delete remote artifacts** immediately after download via `gh api -X DELETE /repos/jvis9999-droid/vd2/actions/artifacts/<artifact_id>` so Actions storage stays ~0 MB.

This keeps the entire trigger → watch → download → link → delete loop inside OpenCode, one blocking `gh run watch` at a time.

## EPISODE SUBFOLDERS — `project/<episode-name>/`

Each episode lives in its own folder under `project/` and is fully self-contained:

```
project/<episode-name>/
  script.txt        # source narration (one paragraph per scene beat)
  manifest.json     # episode single source of truth (scenes, audio_engine, tts_voice/rate/pitch, theme, …)
  out/              # generated audio + renders (gitignored): voiceover_preview.mp3, per-scene *.mp3/*.vtt
```

- `project/manifest.json` (legacy root-level) is kept for backward compatibility only. New episodes use `project/<episode-name>/manifest.json`.
- `scripts/build_audio.py` accepts `--episode <name>` to target `project/<name>/manifest.json` and write per-scene audio + VTT into `project/<name>/out/`, plus a merged `project/<name>/out/voiceover_preview.mp3`. Without `--episode` it falls back to the legacy `project/manifest.json` + `public/assets/` layout.
- Set `audio_engine`, `tts_voice`, `tts_rate`, `tts_pitch` in the episode `manifest.json` (edge-ttst default: `en-US-AndrewMultilingualNeural`, `rate="-4%"`, `pitch="+0Hz"`).
- `build_audio.py` updates the episode manifest with `scenes[].audioFile`, cumulative `startFrame`, `durationInFrames` (from ffprobe), `totalFrames`, and the TTS voice/rate/pitch — so every scene is frame-synced to its narration.
- Never dispatch a GitHub Actions render for voiceover generation; audio is built locally via `build_audio.py` (zero local video rendering).
- `out/` and per-episode `out/` are gitignored — never commit generated audio or renders.

---

## Visual Identity — HUD Brand ("Extreme Logistics & Engineering Documentary")
See `STYLE_BLUEPRINT.md` for the complete aesthetic spec (Deep Obsidian `#0B0E14`, Slate Glass `#131822`, Electric Cyan `#00D2FF` / Safety Amber `#F59E0B` / Safety Red `#FF4D4D` telemetry accents, geometric sans-serif headers with `font-variant-numeric: tabular-nums`, CAD grid overlays, sharp lower-thirds).

**Typography & Multi-Language HUD:** Bold geometric sans-serif (`Inter` / `Montserrat`) with `font-variant-numeric: tabular-nums`. Zero continuous bottom captions—use minimal universal numeric badges (`28 d`, `300 m`, `31 bar`, `4°C`, `98% He / 2% O2`), date stamps (`14.12.2013`), and map pins only.

**Pacing & Audio:** 4–6 second scene cuts (~220–250 scenes per 21–22 minute episode), `-24 dB` ambient bed, `-18 dB` mechanical foley SFX, uncontracted spoken English narration (`en-US-AndrewMultilingualNeural` at `rate="-4%"`). **Buffer Rule:** buffer every 2–3 real media scenes with a cutaway diagram (`XRayFlowCutaway`, `MultiStageCycleDiagram`, `ScaleComparisonOverlay`), a MapLibre map (`SilhouetteTerritoryMap`), or a numeric callout (`PunchInStatCounter`).

HUD engine (`remotion-template/src/`) — frozen during production except template upgrades:
- 10 archetypes: `SilhouetteTerritoryMap` (MapLibre/d3-geo accurate maps), `PunchInStatCounter`, `TranslucentZoneOverlay`, `ThesisStatementCard`, `ActorNodeBoard`, `SplitChecklistPanel`, `TelemetryCurveAndGauge`, `ScaleComparisonOverlay`, `XRayFlowCutaway`, `MultiStageCycleDiagram`.
- Accurate map setup: `maplibre-gl` + Carto Dark Matter for `beacon`/`route`; `world-atlas` + `d3-geo` for `country` silhouettes.
- Real-video rule: fetch `.webm`/`.mp4` from Wikimedia/Pexels/Pixabay, transcode to H.264 30fps via `ffmpeg` for Remotion `<OffthreadVideo>`.
- Thumbnail: cloud-rendered `1280x720` `THUMBNAIL.png` (`BREAKING [LOCATION]` badge, 2-line headline).
- Audio: `edge-tts` + `-24 dB` dark ambient + `-18 dB` transition SFX mix.

## EXTREME LOGISTICS & FAST-ITERATION RULES

### Media Ratio & Pacing
- **75% Real Media** (archival/public-domain/stock clips with Ken Burns) and **25% Motion Graphics & X-Ray Cutaways**.
- **Cut every 4–6 seconds** (~220–250 scenes across 36,482 frames).
- **Buffer every 2–3 real media scenes** with a cutaway diagram (`XRayFlowCutaway`, `MultiStageCycleDiagram`, `ScaleComparisonOverlay`), a MapLibre map (`SilhouetteTerritoryMap`), or a numeric callout (`PunchInStatCounter`).

### Multi-Language Minimal-Text HUD
- **Zero continuous bottom karaoke captions.**
- Use only universal **numeric badges** (`28 d`, `300 m`, `31 bar`, `4°C`, `98% He / 2% O2`), **date stamps**, and **proper nouns / map pins** only.

### Palette & Type
- **Deep Obsidian** (`#0B0E14`), **Slate Glass** (`#131822`), **Electric Cyan** (`#00D2FF`), **Crisp White** (`#F8FAFC`), **Safety Amber** (`#F59E0B`) / **Safety Red** (`#FF4D4D`).
- Geometric sans-serif (`Inter` / `Montserrat`) with `font-variant-numeric: tabular-nums`.

### Fast Alteration & Partial Render Guardrails
- **Never regenerate `voiceover.mp3`** when fixing visual scenes.
- Patch **only visual fields** (`media_path`, `overlay`, `camera_motion`) on specific `scene_id` entries via `Edit` — never touch `start_frame`/`end_frame` or rewrite untouched scenes.
- Support **single-frame PNG still checks**: `npx remotion still MainVideo out/check.png --frame=<FRAME> --scale=0.5`
- Support **partial cloud slice renders**: `--frames=<START>-<END>` (dispatched via `render.yml` `frames` input).

## EDITORIAL SCENE-ROUTING JUDGMENT (beat -> visual archetype, before any media)
`scripts/editorial_routing.py` classifies **every narration beat before media selection**. `scripts/cloud_pipeline.py prepare` runs `enforce_routing_rules()` first and refuses to render a manifest that breaks the contract.

| Narration beat | Archetype |
|---|---|
| Geographic / city / border / island / corridor | `SilhouetteTerritoryMap` (`beacon` or `route`, ~15% of runtime, real vector silhouettes) |
| Statistics / financial figures / percentages / timelines | `PunchInStatCounter` (rolls to the manifest `toValue`/`prefix`/`suffix`, never 0-100) or `TelemetryCurveAndGauge` |
| Multi-actor relationships / institutions / deals | `ActorNodeBoard` |
| Policy contrasts / checklists / multi-factor breakdowns | `SplitChecklistPanel` |
| Core thesis / chapter pivot | `ThesisStatementCard` (`bottom_captions: false` by default) |
| Concrete physical action / place / infrastructure / archival evidence | Real media (75% of runtime) + Ken Burns `slowZoom`/`slowPan` or `TranslucentZoneOverlay` |
| Chamber / vessel vs familiar object scale | `ScaleComparisonOverlay` |
| Cutaway flow / pressure / telemetry | `XRayFlowCutaway` |
| Airlock / equalization / filtration cycle | `MultiStageCycleDiagram` |

Enforced invariants (`enforce_routing_rules`, hard failure):
- Real media >= 75% of runtime; full-screen graphics <= 25% by runtime **and** by scene count.
- Map runtime 8-22% of runtime (target ~15%); a geographic beat may not render as a generic stock clip.
- Never two full-screen graphics back-to-back: at least **2 real-media scenes** between infographics.
- **Buffer every 2–3 real media scenes** with a cutaway diagram (`XRayFlowCutaway`, `MultiStageCycleDiagram`, `ScaleComparisonOverlay`), a MapLibre map (`SilhouetteTerritoryMap`), or a numeric callout (`PunchInStatCounter`).
- **4-6s cut rhythm (hard rail 2-8s)**; transition mix **70% snap / 20% cross-dissolve / 10% directional wipe**.
- Every real-media beat carries a camera-literal `media_query` **plus 2–3 ordered `fallback_queries`**.
`GOMOTION_ROUTING_STRICT=1` promotes archetype-drift warnings (a map beat rendered as stock footage, a physical beat rendered as a full-screen card) into hard failures.

## Monetization-Safe Media, Camera-Literal Queries & Video Quota (mandatory for every fetch)
- License filter: only Pexels API, Pixabay API, or Wikimedia Commons where license is `Public domain`, `CC0`, `CC-BY-3.0`, or `CC-BY-4.0`. Reject `CC-BY-SA`, `NC`, `ND`, `All Rights Reserved`, and watermarked stock domains.
- Attribution: every selected asset must record license + author + source URL; `scripts/cloud_pipeline.py` writes `ATTRIBUTION.txt` (repo root and `out/`) and the cloud run publishes it as an artifact.
- **Camera-literal query rule:** every `media_query` in `project/manifest.json` must name a concrete, filmable subject/location (`"industrial pressure vessel"`, `"cryogenic storage tank"`, `"shipyard crane"`, `"factory control room"`, `"subsea pipeline"`), never an abstract concept (`"logistics efficiency"`, `"engineering breakthrough"`, `"supply chain optimization"`). **Banned abstract search terms:** `RED TAGS`, `LEGAL TRAP`, `INSURANCE TRAP`, `MASTER PLAN`, `VERIFIED`, `ATTRIBUTED`, `ANALYSIS` — these never reach a stock API; `is_abstract_query()` rewrites them to concrete physical B-roll. 2–3 concrete nouns only; never full sentences.
- **Mandatory per-scene `fallback_queries`:** every real-media scene carries 2–3 ordered fallbacks stepping from specific location + subject to broader visual-literal equivalents (e.g. `"cryogenic storage tank exterior"` → `"industrial tank facility"` → `"industrial plant exterior"`). `ensure_query_contract` rewrites abstract primaries and fills the ladder automatically; `validate_routing` fails the render if a real-media beat has fewer than 2 usable fallbacks.
- Multi-candidate scoring (`fetch_media_smart` in `scripts/cloud_pipeline.py`): the **top 5 candidates per query** from Pexels, Pixabay and Wikimedia Commons **plus matching `project/assets/` local-archive files**, scored **before** download.
  - Landscape only (`width > height`) for the 16:9 canvas — portrait/square assets are rejected.
  - Minimum HD width `1280px` (documented relaxed tier `960px` only when no HD candidate exists), plus subject matching against narration, `visual_subject`, `location`/`region` and query terms; series locations boosted.
  - Hard rejects: space/NASA/astronaut/Mars, moon-landing/rocket-launch, anime/cartoon, watermarked domains, **wrong-country flags and foreign landmarks when a country/city is anchored** (Eiffel Tower, Big Ben, Statue of Liberty, Burj Khalifa, Tokyo Tower …), **clips tagged flower/animal/deer/tank/skyscraper/city**, and **generic abstract/crystal/particle loops on concrete place or infrastructure beats**.
  - Hard duplicate guard: an asset id, download URL or long title can never repeat **anywhere in the episode**; the previous-scene clip is always excluded.
  - Below-threshold scores trigger the ordered `fallback_queries` ladder + auto-generated camera-literal terms; the closest match is used only as a logged last resort so no scene goes blank.
- Video Quota (45%+ .mp4): every `"type": "broll"` scene MUST download an actual `.mp4`/`.webm` video from Pexels/Pixabay/Wikimedia Video, transcoded to H.264 30fps with a `_poster.jpg`.
- Thumbnail safeguard: `thumbnail.image` must resolve to an existing verified still (`.jpg/.jpeg/.png/.webp`) or an extracted video `*_poster.jpg` — **never a video path** (Remotion `<Img>` cannot load `.mp4`). `prepare()` re-validates the suffix and clears anything that is not a still.

## Cloud Pipeline — Parallel Downloads & Canvas Pre-scaling (`scripts/cloud_pipeline.py`)

- **6-worker parallel downloads:** `fetch_media_smart` dispatches scene media selection/download across a `ThreadPoolExecutor(max_workers=6)`. Dedup state (`used_ids`/`used_urls`/`used_titles`) is guarded by a lock so parallel workers never reuse the same asset. Every real-media scene still gets its own ordered `fallback_queries` ladder and is scored before download.
- **25s per-request timeout:** `http_get_bytes` enforces a 25s timeout per media request so a stalled host cannot block the download pool; a failed download falls to the next ranked candidate.
- **Canvas pre-scaling (`-preset ultrafast`):** every downloaded stock clip is pre-scaled to the target canvas resolution — `640x360` for the 360p draft or `1920x1080` for 1080p — via `ffmpeg -vf scale=...:force_original_aspect_ratio=decrease,pad=... -c:v libx264 -preset ultrafast -crf 28`. Remotion renders at native resolution with no per-frame rescale cost. `CANVAS_WIDTH`/`CANVAS_HEIGHT` are injected from the render quality.

- Lead-magnet CTA: scenes flagged `qrCta: true` render a real QR code card (`QrCard`, `scripts/generate_qr.py` writes `public/assets/qr_code.png` with `ERROR_CORRECT_H`) over the CTA frame instead of a text-only card.
- Template hygiene: removed `VIDRUSH`/`GOMOTION` branding, `MALAYSIA - JOHOR - SINGAPORE` map footer, and placeholder labels `MASTER PLAN` / `VERIFIED` / `ATTRIBUTED` / `ANALYSIS` / `VERIFIED FIGURE`. Kinetic text cards are capped to 6 words.

## AUDIO SWITCHER (3-mode) — `scripts/build_audio.py`
Set `"audio_engine"` in `project/manifest.json`:

- **`"edge-tts"` (default):** free, zero-quota `.mp3` narration via Microsoft edge-tts (`en-US-AndrewMultilingualNeural`, `rate="-4%"`) with exact word-level timestamps (`.vtt` via WordBoundary events). No API keys, no rate limits — safe on GitHub Actions free tier.
- **`"ai-studio"`:** Gemini TTS (`gemini-2.5-flash-preview-tts`) with automatic multi-key rotation across `GEMINI_API_KEY_1` / `GEMINI_API_KEY_2` / `GEMINI_API_KEY_3` on HTTP 429 rate limits. Approximate even-split timestamps.
- **`"custom"`:** use pre-made `.mp3`/`.wav` files referenced per scene via `audioFile`; sidecar `.vtt` reused if present, else even-split.

`build_audio.py` writes `public/assets/<scene-id>.mp3` + `.vtt`, then updates `project/manifest.json` with `audioFile`, cumulative `startFrame`, and `durationInFrames` (from `ffprobe`) so every scene is frame-synced to its narration.

---

## Silent `manifest_gz_b64` render trigger (supports 60-min scripts)
Every render compresses `project/manifest.json` to `manifest_gz_b64` and dispatches the cloud run. The manifest is decoded **in memory with `set +x`** (never printed in public logs) and never stored in git.

0. **Load GH_TOKEN** from `C:\Users\iskan\.config\opencode\.env` (or extract the `ghp_` token from `git remote -v`) into `$env:GH_TOKEN` before every `gh` call.
1. **Compress the manifest** (one-liner, produces a single base64 string):
   ```
   gzip -c project/manifest.json | base64 -w0
   ```
2. **Trigger the cloud render** (decodes silently in memory, renders on a single cached runner):
   ```
   gh workflow run render.yml -f manifest_gz_b64="$(gzip -c project/manifest.json | base64 -w0)" -f quality=360p
   ```
   Use `-f quality=1080p` for the full 1080p / 30 fps render.
3. **Watch** via a single **blocking** `gh run watch <run_id> --exit-status` (15-minute shell timeout) until completion — never open GitHub in a browser, never poll in a loop. Prefer `.\scripts\watch_render3.ps1 <run_id> <project-slug>`.
4. **Download** every QA artifact to `./out/<project-slug>/`:
   ```
   gh run download <run_id> -n DRAFT_360p -n qa_grid -n THUMBNAIL -n ATTRIBUTION -D ./out/<project-slug>/
   ```
   This writes `DRAFT_360p.mp4`, `qa_grid.jpg`, `THUMBNAIL.png` and `ATTRIBUTION.txt` into `./out/<project-slug>/`. Then move any stale root-level files into `out/<project-slug>/` (overwriting stale files).
5. **Delete the remote artifact** immediately via `gh api` so storage stays at 0 MB:
   ```
   # list artifact IDs
   gh api /repos/jvis9999-droid/vd2/actions/artifacts
   # delete each artifact after download
   gh api -X DELETE /repos/jvis9999-droid/vd2/actions/artifacts/<artifact_id>
   ```

## Cloud Render Progress Monitoring
Immediately after every `gh workflow run render.yml ...`, run `python scripts/watch_ci.py` so the user sees live automatic progress until completion. It polls the GitHub Actions API every 20s for the latest run matching HEAD SHA.

## Auto-Watch & Download Rule (100% inside OpenCode, no browser)
After every `gh workflow run render.yml` (and whenever asked to "render 1080p"), OpenCode MUST:

0. **Load GH_TOKEN** from `C:\Users\iskan\.config\opencode\.env` (or extract the `ghp_` token from `git remote -v`) into `$env:GH_TOKEN` before every `gh` call.
1. Trigger the run: `gh workflow run render.yml -f manifest_gz_b64="$(gzip -c project/manifest.json | base64 -w0)" -f quality=360p` (or `1080p`).
2. Watch the run via a single **blocking** `gh run watch <run_id> --exit-status` command (15-minute shell timeout) until completion — never open GitHub in a browser, never poll in a loop. Prefer `.\scripts\watch_render3.ps1 <run-id> <project-slug>`.
3. If the run fails, auto-fetch the failed job logs, apply fixes, re-trigger, and re-watch the new run.
4. Once the run succeeds, download artifacts to `./out/<project-slug>/` via `gh run download <run_id> -D ./out/<project-slug>/ --clobber`, then move any stale root-level files into `out/<project-slug>/` (overwriting stale files).
5. **Immediately delete the remote artifact** via `gh api -X DELETE /repos/jvis9999-droid/vd2/actions/artifacts/<artifact_id>` so storage stays at 0 MB.
6. Report the local paths of the downloaded artifacts (and print clickable `file:///D:/vidrush%20documentary/out/<project-slug>/...` links).

This keeps the entire trigger → watch → download → delete loop inside OpenCode, one blocking `gh run watch` at a time.

## Repo Hygiene & Blueprint
- `reference/` and `out/` are in `.gitignore`; never commit downloaded media or renders.
- Save a complete `project/manifest_template.json` demonstrating all 10 archetypes (including `beacon` and `route` maps + `ActorNodeBoard`).
- Future episodes ONLY edit `project/manifest.json`; `remotion-template/` is the frozen engine.

## AUTONOMOUS 360p -> qa_grid.jpg VISION SELF-AUDIT LOOP (never manual re-prompting)
`scripts/qa_self_audit.py` owns the whole loop; every render stays 100% on GitHub Actions.

```
python scripts/qa_self_audit.py check        # free local query-contract pre-pass (no render)
python scripts/qa_self_audit.py run          # dispatch 360p -> watch -> download -> delete -> vision audit -> auto-repair (max 3 passes)
python scripts/qa_self_audit.py audit --grid out/qa_grid.jpg   # audit an existing grid only
python scripts/qa_self_audit.py promote      # gated 1080p render (refused unless the last 360p audit was clean)
```

Each pass MUST:
1. Dispatch `render.yml` 360p with `manifest_gz_b64` (gzip + base64 via `gh api ... /dispatches`, never committed, never printed).
2. Block on a single `gh run watch <run_id> --exit-status` (no polling loops).
3. Download `DRAFT_360p.mp4`, `qa_grid.jpg`, `THUMBNAIL.png`, `ATTRIBUTION.txt` into `./out/`, then **delete every remote Actions artifact** (`gh api -X DELETE .../actions/artifacts/<id>`) so storage stays ~0 MB, far below the 500 MB cap.
4. Inspect **every panel** of `./out/qa_grid.jpg` against its narration with a vision-capable model (Gemini 2.5 Flash). Grid labels `S0..Sn` map to scenes `1..n`.
5. Flag wrong-country flags/landmarks, abstract filler on concrete beats, blank frames and subject mismatches; rewrite **only** those scenes' `media_query` / `fallback_queries` (2–3 ordered fallbacks, camera-literal) in `project/manifest.json`.
6. Re-run the 360p draft. Stop at 3 passes; state is persisted in `build/qa_audit_state.json`.
7. **Never promote to 1080p until a 360p `qa_grid.jpg` pass is clean** with zero mismatched panels; `qa_self_audit.py promote` enforces this gate.

## Zero-App-Switching Commands (OpenCode)
- `approve` (draft): `python scripts/qa_self_audit.py run` — dispatch 360p, block on `gh run watch`, download artifacts to `./out/<project-slug>/`, delete remote artifacts, then run the vision self-audit and auto-repair loop (up to 3 passes). Load `GH_TOKEN` before every `gh` call.
- `final` / `render 1080p`: `python scripts/qa_self_audit.py promote` — refused unless the last 360p `qa_grid.jpg` audit was clean; otherwise identical watch → download → delete flow with `quality=1080p` into `out/<project-slug>/`.
- Raw fallback (only if the script is unavailable): load `GH_TOKEN` from `.env` (or `git remote -v`), then `gh workflow run render.yml -f manifest_gz_b64="$(gzip -c project/manifest.json | base64 -w0)" -f quality=360p`, block on `gh run watch <run_id> --exit-status`, download all four artifacts into `out/<project-slug>/`, delete them via `gh api`, and run the audit loop before any 1080p promotion.

## Fast Alteration & Partial Render Guardrails

- **Never regenerate `voiceover.mp3` when fixing visual scenes.** Patch only visual fields (`media_path`, `overlay`, `camera_motion`) on specific `scene_id` entries via `Edit` without touching `start_frame`/`end_frame` or rewriting untouched scenes.
- **Never run full local `.mp4` renders on Windows.** Use single-frame PNG still checks (`npx remotion still MainVideo out/check.png --frame=<FRAME> --scale=0.5`) and partial cloud slice renders (`--frames=<START>-<END>`) for fast spot-fixes.
- Partial frame-range renders are dispatched via `render.yml` with an optional `frames` input (e.g. `5700-5880`). When `frames` is blank, the full timeline renders by default.
- All scene audio/timing (`startFrame`, `end_frame`, `durationInFrames`) remains frozen during visual-only patches; only visual fields are re-rendered.

## ORCHESTRATOR RULE — Gemini Worker is mandatory for ALL vision & image tasks
Any active chat model (`Qwen`, `Kimi`, `GLM`, `Nemotron`) acts as the **code/shell orchestrator** and MUST invoke `python scripts/gemini_worker.py` for all:
- **Video analysis** (`analyze-video`): never read `.mp4` into chat context.
- **B-roll / QA image audits** (`audit-image`): never read `.jpg`/`.png` into chat context.
- **Script & manifest planning** (`generate-text`): delegate all creative text generation to Gemini.
- **Cutaway / illustration generation** (`generate-image`): 15s timeout with `gemini-3.1-flash-lite-image`, falling back to procedural Pillow rendering.
- **Never render `1080p` before user sign-off on `360p`.**

```bash
# Video analysis (extracts frames, sends to Gemini Vision)
python scripts/gemini_worker.py analyze-video --video out/DRAFT_360p.mp4 --prompt "..."
# B-roll audit
python scripts/gemini_worker.py audit-image --image out/qa_grid.jpg --sentence "..."
# Text generation
python scripts/gemini_worker.py generate-text --prompt "..." --json
# Image generation (cutaway style)
python scripts/gemini_worker.py generate-image --prompt "..." --cutaway --output assets/cutaways/01_foo.png
```

## Git credentials (avoid the account-selector popup)
- `GITHUB_TOKEN` is **not** in `.env`; it comes from Git Credential Manager. To stop Windows Git Credential Manager popups on push:
  - `git config credential.helper ""` (locally, disables the popup)
  - `git remote set-url origin https://jvis9999-droid:${GITHUB_TOKEN}@github.com/jvis9999-droid/vd2.git` (embed the PAT in the remote URL)
- When cloning fresh repos, add the same rule: disable `credential.helper` and embed the PAT in the origin URL so `gh`/`git` never prompts interactively on headless runners.
