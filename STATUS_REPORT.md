# Status Report — Steps 1 & 2

## Step 1 — Cleanup (COMPLETE)

Deleted the old demo `project/manifest.json` (62.1 KB) and all leftover demo media/audio inside `remotion-template/public/`.

**`project/` now contains only:**
- `manifest_template.json`
- `ep01_saturation_diving_script.txt`

**[project/](file:///D:/vd2/project)**

**`remotion-template/public/` now contains only:**
- `media/` (empty subdirectory)

**[remotion-template/public/](file:///D:/vd2/remotion-template/public)**

## Step 2 — `build_audio.py` input requirements (CONFIRMED) + blocker

**`build_audio.py` does NOT accept a raw script `.txt` directly.** It expects a `manifest.json` file (via `--episode <name>` targeting `project/<name>/manifest.json`, or legacy `project/manifest.json`) that contains a `scenes[]` array where each scene has a `sentence`/`narration` field. It then:
- Generates per-scene `.mp3` + `.vtt` (even-split word-level timestamps)
- Optionally merges into `voiceover_preview.mp3`
- Writes `audioFile`, `startFrame`, `durationInFrames`, `timestampFile` back into the manifest

I created a temporary manifest from `ep01_saturation_diving_script.txt` (one scene per paragraph, 64 scenes) and ran `build_audio.py`, but **audio generation could not complete** because both TTS engines are non-functional in this environment:

| Engine | Result |
|--------|--------|
| `edge-tts` | IP rate-limited/blocked (close code 1006). Got through ~46 of 64 scenes, then failed on connection retries. Single-scene attempt also blocked. |
| `ai-studio` (Gemini) | HTTP 400 Bad Request: `audio/L16` is not a valid `responseMimeType` for the current `streamGenerateContent` endpoint (allowed: `text/plain`, `application/json`, `application/xml`, `application/yaml`). The `tts_ai_studio()` function in `build_audio.py` uses an outdated request format. |

**No `voiceover.mp3` or timestamps JSON was produced.**

## Cleanup performed

I removed my temporary `project/manifest.json` and the partial `public/assets/` output so `project/` is restored to just the two required files. No temp artifacts remain.

## Recommended next steps (your call)

1. **Wait for edge-tts rate limit to reset** (typically short), then re-run `build_audio.py` with `audio_engine: edge-tts`.
2. **Fix the Gemini TTS request format** in `scripts/build_audio.py`'s `tts_ai_studio()` (replace `audio/L16` responseMimeType with the currently-supported audio output config), then run with `audio_engine: ai-studio`.
3. **Use `custom` mode** if you have pre-made `.mp3` files + sidecar `.vtt` timestamps.

Once a TTS path works, re-run `scripts/build_audio.py` and I'll report the exact total audio duration in seconds and confirm the output paths (per the task, I have NOT built `manifest.json` yet).
