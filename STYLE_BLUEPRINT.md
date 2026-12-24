# Style Blueprint — Extreme Logistics & Engineering Documentary

**Channel:** Extreme Logistics & Engineering Documentary (factory-scale machines, vessels, chambers, cryogenics, pressure systems, heavy infrastructure).  
**Core mechanic:** industrial documentary pacing, text-free HUD visuals, numeric telemetry badges, map pins, cutaway diagrams, and scale comparison — no narration-dependent captions.  
**Visual identity:** Deep Obsidian canvas, Slate Glass surfaces, Electric Cyan + Safety Amber telemetry accents, geometric sans-serif HUD, CAD grid overlays, sharp lower-thirds.

---

## 1. PALETTE — Deep Obsidian + Electric Cyan (HUD Brand)

| Role | Hex | Usage |
|------|-----|-------|
| Background | `#0B0E14` | Root canvas, full-canvas deep obsidian |
| Surface panel | `#131822` | Slate Glass — cards, stat boxes, HUD panels, lower-third containers |
| Border / hairline | `#202938` | CAD grid lines, panel borders |
| Primary text | `#F8FAFC` | Crisp White — headlines, body copy |
| Muted text | `#94A3B8` | Subtitles, metadata, secondary labels |
| **Electric Cyan accent** | `#00D2FF` | Flow arrows, active telemetry, hotspot rings, stat highlights, connector lines |
| **Safety Amber** | `#F59E0B` | Warning / pressure telemetry, caution badges, medium-priority callouts |
| **Safety Red** | `#FF4D4D` | Critical / danger telemetry, emergency state, cut-off points |
| Grid ink | `rgba(0,210,255,0.075)` | Subtle CAD grid overlay |
| Accent glow | `rgba(0,210,255,0.35)` | Cyan neon glow behind key numbers |

---

## 2. TYPOGRAPHY & MULTI-LANGUAGE HUD

- **Font:** Bold geometric sans-serif (`Inter` / `Montserrat`), `fontWeight: 800-900`, `letterSpacing: -0.02em`, `font-variant-numeric: tabular-nums` so numeric badges (`28 d`, `300 m`, `31 bar`, `4°C`, `98% He / 2% O2`) lock vertically without jitter.
- **Zero continuous bottom captions:** never run a scrolling/subtitle band across the bottom. Use only minimal universal HUD elements:
  - Numeric badges (`28 d`, `300 m`, `31 bar`, `4°C`, `98% He / 2% O2`),
  - Date stamps (`14.12.2013`),
  - Map pins only.
- **Headers:** `72px-96px`, Crisp White `#F8FAFC`, `text-shadow: 0 4px 18px rgba(0,0,0,0.85)`, uppercase.
- **Section header / stat label:** `48px-64px`, Crisp White `#F8FAFC`.
- **Body:** `28px-36px`, `#F8FAFC`.
- **Stat numbers:** `>= 56px`, bold, Electric Cyan `#00D2FF` for active metrics, Safety Amber `#F59E0B` for warning, Safety Red `#FF4D4D` for critical.
- **Serif reserved:** Legal / engineering evidence callouts only (Georgia), `28px-36px`, italic.
- **Multi-language safe:** avoid language-specific idioms; every on-screen number/date/pin must be universally readable without translation.

---

## 3. CAD GRID OVERLAY (HUD Brand)

- Base canvas `1920x1080 @ 30fps`, root `width: '100%', height: '100%'`, background `#0B0E14`.
- CAD grid: `linear-gradient(rgba(0,210,255,.075) 1px, transparent 1px)` ×2, `backgroundSize: 48px 48px`, `opacity: 0.075`, `pointerEvents: none`, `zIndex: 0`. Full-canvas, subtle — reads as architectural drafting paper.
- Vignette: `radial-gradient(circle, transparent 45%, rgba(11,14,20,0.5) 100%)`, subtle, over media.

---

## 4. MAP ENGINE (Ready-Made, Accurate)

- **City / Strait / Corridor (`mode: "beacon"` / `"route"`):** MapLibre GL JS with Carto Dark Matter / OpenFreeMap dark vector tiles, styled to Deep Obsidian + Electric Cyan. Real lat/lng coordinates. Smooth camera `flyTo` zoom, pulsing cyan beacon, bright glowing cyan dashed route arc with distance callout. Never black route lines.
- **Country Silhouette (`mode: "country"`):** `world-atlas` (`countries-50m.json`) + `d3-geo` for crisp national/regional outlines with zero network dependency.
- Map pins only as location markers — no text-heavy callouts on maps.

---

## 5. SCENE / TEMPLATE MECHANICS (HUD Archetypes)

All templates in `remotion-template/src/` with the new palette:

- `ThesisStatementCard` — full-screen dark editorial punch card, Electric Cyan highlight block on key phrases. Bottom captions `false` by default.
- `PunchInStatCounter` — rolling number over Ken Burns real photos/clips, `>=56px`.
- `TranslucentZoneOverlay` — semi-transparent Electric Cyan highlight box + white label card over aerial imagery.
- `SilhouetteTerritoryMap` — accurate map engine (see Section 4).
- `ActorNodeBoard` — obsidian canvas linking 2–4 actors with crisp right-angle cyan connector lines, framed portrait cards, uppercase name/role labels (badges above labels, zero overlap).
- `SplitChecklistPanel` — 40/60 split: dark glass checklist left, full-bleed Ken Burns right.
- `TelemetryCurveAndGauge` — glowing milestone line chart + animated radial donut ring (`0% → 100%`).
- `ScaleComparisonOverlay` — side-by-side silhouette comparison contrasting an extreme chamber/vessel against a familiar object (human figure, car, camper van, city bus).
- `XRayFlowCutaway` — text-free `1920x1080` cutaway PNG with animated cyan/amber flow arrows, pulsing hotspot rings, numeric telemetry tags.
- `MultiStageCycleDiagram` — step-by-step animated airlock / pressure equalization / scrubber filtration cycle with synchronized tabular counter ticks.
- `KineticQuoteCard`, `InteractiveMapPin`, `AnimatedBarChart`, `LegalDocHighlight` — legacy components retained for compatibility.

### 5.1 Beat -> archetype routing (enforced before media selection)

| Beat category | Archetype | Notes |
|---|---|---|
| Geographic / city / border / island / corridor | `SilhouetteTerritoryMap` | `beacon` or `route`, real vector silhouettes, ~15% of runtime |
| Statistics / financial figures / percentages / timelines | `PunchInStatCounter` / `TelemetryCurveAndGauge` | numbers >= 56px, timeline beats use the curve+gauge |
| Multi-actor relationships / institutions / deals | `ActorNodeBoard` | 2–4 framed actors, right-angle cyan connectors |
| Policy contrasts / checklists / multi-factor | `SplitChecklistPanel` | 40/60 glass checklist + Ken Burns evidence |
| Core thesis / chapter pivot | `ThesisStatementCard` | bottom captions `false` by default |
| Concrete physical action / place / infrastructure / archival | Real media | `slowZoom`/`slowPan` or `TranslucentZoneOverlay` |
| Chamber / vessel vs familiar object scale | `ScaleComparisonOverlay` | silhouette side-by-side, numeric badges |
| Cutaway flow / pressure / telemetry | `XRayFlowCutaway` | text-free cutaway, flow arrows, hotspot rings |
| Airlock / equalization / filtration cycle | `MultiStageCycleDiagram` | synchronized tabular counter ticks |

`scripts/editorial_routing.py` classifies each beat and `enforce_routing_rules()` raises before rendering when a geographic beat has no map, two full-screen graphics sit back-to-back, graphics exceed 25%, or a real-media beat lacks a camera-literal query + 2–3 fallbacks. `GOMOTION_ROUTING_STRICT=1` also fails on archetype drift.

---

## 6. PACING & DOCUMENTARY RULES

- Canvas `1920x1080 @ 30fps`.
- Labels `>= 36px`, stat numbers `>= 56px`, thesis punchlines `>= 72px`.
- Mix: **75% Real Media** (archival/public-domain/stock clips with Ken Burns) / **25% Motion Graphics & X-Ray Cutaways**. Every `"type": "broll"` scene downloads actual `.mp4` video.
- Cut cadence: **4–6 second scene cuts** (~220–250 scenes across 36,482 frames).
- **Buffer every 2–3 real media scenes** with a cutaway diagram (`XRayFlowCutaway`, `MultiStageCycleDiagram`, `ScaleComparisonOverlay`), a MapLibre map (`SilhouetteTerritoryMap`), or a numeric callout (`PunchInStatCounter`).
- Cold open hook (scenes 1-3): shocking figure / contradiction, never a greeting.
- Pattern interrupts every `45-60s`.
- **Buffer Rule (enhanced):** NEVER place two full-screen infographics back-to-back; require at least **2 real media scenes** between any two full-screen graphics. Additionally, **buffer every 2–3 real media scenes** with a cutaway diagram (`XRayFlowCutaway`, `MultiStageCycleDiagram`, `ScaleComparisonOverlay`), a MapLibre map (`SilhouetteTerritoryMap`), or a numeric callout (`PunchInStatCounter`).
- **Media split (enforced):** real media >= 75% of runtime, full-screen graphics <= 25% by runtime **and** scene count.
- **Location-First Rule (enforced):** Whenever narration introduces a new city, border, island, capital, or spatial relationship, insert a 4–5s `SilhouetteTerritoryMap` (`beacon` or `route`) to anchor geographically. Map runtime must stay between **8% and 22%** (target ~15%).
- **Cut rhythm (enforced):** 4–6s average scenes (hard rail 2–8s), transition mix **70% snap / 20% cross-dissolve / 10% directional wipe**; `validate_routing` fails renders outside the mix.
- Ken Burns: image `scale 1 → 1.10` over scene duration.
- Audio: `edge-tts` (`en-US-AndrewMultilingualNeural`, `rate="-4%"`) uncontracted spoken English narration, mixed over `-24 dB` dark ambient bed and `-18 dB` mechanical foley SFX.

---

## 7. MEDIA SELECTION & LICENSE (monetization-safe, mandatory)

### 7.1 License & source whitelist
- Only Pexels API, Pixabay API, Wikimedia Commons: `CC0`, `Public Domain`, `CC-BY-3.0`, `CC-BY-4.0` (plus the native Pexels / Pixabay licenses). Reject `NC`, `ND`, `SA`, `All Rights Reserved`, watermarked stock domains.
- Every selected asset writes `License`, `Author` and `Source` into `ATTRIBUTION.txt` (repo root and `out/`).

### 7.2 Camera-literal query rule (anti-mismatch)
- Every `media_query` in `project/manifest.json` MUST describe a **concrete, filmable subject or location**: a thing the camera can physically point at.
  - GOOD: `"industrial pressure vessel"`, `"cryogenic storage tank"`, `"shipyard crane"`, `"factory control room"`, `"subsea pipeline"`.
  - BAD: `"logistics efficiency"`, `"engineering breakthrough"`, `"supply chain optimization"` — these are narration ideas, not shots.
- 2–3 concrete nouns only (topic + location). Never pass full sentences to stock APIs.
- **Mandatory per-scene `fallback_queries`: 2–3 ordered entries** stepping from specific location + subject to broader visual-literal equivalents:
  `"cryogenic storage tank exterior"` → `"industrial tank facility"` → `"industrial plant exterior"`.
- `ensure_query_contract()` rewrites abstract primaries, strips filler words/duplicates and fills the ladder; `validate_routing` fails any real-media beat with fewer than 2 usable fallbacks. A real-media scene without a camera-literal query cannot render.

### 7.3 Multi-candidate scoring (automatic, in `scripts/cloud_pipeline.py`)
For each scene the pipeline fetches the **top 8 candidates per query** from Pexels, Pixabay and Wikimedia Commons **plus matching `project/assets/` local-archive files**, scores them **before** downloading, and never reuses a clip:
- **Landscape + HD enforcement:** reject any asset where `width <= height`; require `width >= 1280px` (documented `960px` relaxed tier only when no HD candidate exists).
- **Subject matching:** reward overlap with scene narration, `visual_subject`, `location`/`region`, and query terms; boost series locations.
- **Hard rejects:** space/NASA/astronaut/Mars imagery, moon-landing or rocket-launch footage, anime/cartoon/unicorn, watermarked domains, **wrong-country flags and foreign landmarks when a country/city is anchored**, and **crystal/particle/abstract loops on concrete place or infrastructure beats**.
- **Soft penalties:** abstract loops on abstract beats, unknown dimensions, low resolution, portrait-ish assets.
- **Duplicate guard (episode-wide):** the same asset id, download URL or long title can never appear twice in the whole video; the previous scene's clip is always excluded.
- If the best score is below the relevance threshold, the pipeline retries the ordered `fallback_queries` ladder and auto-generated simpler terms before settling for the closest match; a scene never goes blank.

### 7.4 Delivery format
- Real video: transcode fetched `.webm`/`.ogg`/`.mov` to H.264 30fps via `ffmpeg` for Remotion `<OffthreadVideo>`; always extract a `_poster.jpg`.
- At least 30–40% of real B-roll scenes use actual moving video clips; every `"type": "broll"` scene must download a real `.mp4`/`.webm`.
- Lower-third source tags on every real-media scene (Wikimedia Commons / Pexels / Pixabay / LOCAL ARCHIVE).
- Thumbnail: the `thumbnail.image` must be an existing verified still (`.jpg/.jpeg/.png/.webp`) or an extracted `*_poster.jpg` frame — never a video path; `prepare()` clears non-still values before render.

---

## 8. AUTONOMOUS QA — 360p DRAFT -> VISION SELF-AUDIT -> 1080p GATE

- Rendering is 100% cloud (`render.yml` via `manifest_gz_b64`); the laptop never encodes.
- `python scripts/qa_self_audit.py run` dispatches a **360p** draft, blocks on one `gh run watch`, downloads `DRAFT_360p.mp4`, `qa_grid.jpg`, `THUMBNAIL.png`, `ATTRIBUTION.txt` into `./out/`, then deletes every remote Actions artifact (storage ~0 MB).
- A vision-capable model audits **every** panel of `qa_grid.jpg` against its narration. Grid cell `S{n}` maps to scene `n+1`.
- Only the flagged scenes are rewritten in `project/manifest.json` (`media_query` + 2–3 camera-literal `fallback_queries`); a clean scene is never touched.
- Up to **3 audit passes**. State lives in `build/qa_audit_state.json`.
- 1080p promotion is blocked until a 360p audit returns zero mismatched panels; `qa_self_audit.py promote` enforces the gate and performs the same watch/download/delete cycle.

---

---

## 9. FAST ALTERATION & PARTIAL RENDER GUARDRAILS

- **Never regenerate `voiceover.mp3` when fixing visual scenes.** Patch only visual fields (`media_path`, `overlay`, `camera_motion`) on specific `scene_id` entries via `Edit` without touching `start_frame`/`end_frame` or rewriting untouched scenes.
- **Never run full local `.mp4` renders on Windows.** Use single-frame PNG still checks (`npx remotion still MainVideo out/check.png --frame=<FRAME> --scale=0.5`) and partial cloud slice renders (`--frames=<START>-<END>`) for fast spot-fixes.
- Partial frame-range renders are dispatched via `render.yml` with an optional `frames` input (e.g. `5700-5880`). When `frames` is blank, the full timeline renders by default.
- All scene audio/timing (`startFrame`, `end_frame`, `durationInFrames`) remains frozen during visual-only patches; only visual fields are re-rendered.

**Build id:** Extreme Logistics & Engineering Documentary v1 (HUD telemetry + autonomous QA) — `project/manifest.json` is the single source of truth; no `.tsx` edits during production; render 100% via GitHub Actions (`./out/`).


---

## 10. REFERENCE VIDEO ANALYSIS

```json
{
  "cut_cadence": {
    "avg_duration_sec": 3.8,
    "range_sec": [1.5, 12.0],
    "rhythm": "variable"
  },
  "media_ratio": {
    "real_footage_pct": 65,
    "animation_pct": 25,
    "overlay_pct": 10
  },
  "numeric_overlays": {
    "style": "Bold sans-serif numerals in warm gold/yellow paired with compact white supporting text and dark backing plates for high contrast at sea.",
    "examples": ["2013", "9 d", "159 d", "30 L/h", "≈ 4 m", "140°W", "159 d 16 h 58 min"],
    "typography": "Heavy sans-serif, often bottom-left or bottom-right aligned, accompanied by small unit labels."
  },
  "map_graphics": {
    "type": "Global satellite projection and regional coastal maps",
    "style": "Curved red geodesic trajectory lines connecting departure and arrival circles, with dashed progression markers and red coordinate pins.",
    "patterns": ["Zoom-in from global to regional", "Red curved arc tracing ocean route", "Circular target radius for ports and islands"]
  },
  "pacing_rules": {
    "cuts_per_minute": 16,
    "transitions": ["Hard cuts", "Smooth matches", "Split-screen comparisons", "Fade to dark"],
    "buffer_pattern": "Alternates between dramatic real-world ocean footage and technical 3D cutout schematics or map animations every 15-30 seconds to maintain intellectual engagement."
  },
  "summary_guidelines": "This mini-documentary style relies on a brisk, variable cut cadence averaging under 4 seconds per shot to maintain viewer engagement through a narrative of endurance. Real-world archival and on-board footage (65%) is interspersed with 3D cutaway animations of the vessel's internal structure and mechanics (25%) and geographic map trajectories (10%). Numeric overlays use a distinct gold-and-white sans-serif badge system positioned consistently in the lower frame quadrants. Map graphics feature clean, curved red geodesic arcs tracking progress across ocean basins. Transitions are primarily hard cuts paired with authoritative narration, creating an immersive, high-information documentary rhythm."
}
```