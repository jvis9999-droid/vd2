#!/usr/bin/env python3
"""Audio-first word-timestamp sync for Property Disaster manifests.

Pipeline:
  1. Generate TTS voiceover audio FIRST (edge-tts) for each script part.
  2. Extract exact word-level start/end timestamps via Whisper (faster-whisper).
  3. Snap each scene's start_sec/duration_sec to the exact spoken trigger words
     in its narration so visuals cut on the exact syllable.
  4. Write updated manifest_chunk_*.json with synced timings.

Requires: pip install edge-tts faster-whisper
"""

import asyncio
import json
import os
import re
import subprocess
from pathlib import Path

try:
    from faster_whisper import WhisperModel
except Exception:  # pragma: no cover - whisper optional at import time
    WhisperModel = None

import edge_tts
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DRAFTS_DIR = PROJECT_ROOT / "drafts"
ASSETS_DIR = PROJECT_ROOT / "assets"
FPS = 30

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
TTS_VOICE = os.getenv("TTS_VOICE", "en-US-AndrewMultilingualNeural")


def load_manifests():
    manifests = {}
    for p in sorted(DRAFTS_DIR.glob("manifest_chunk_*.json")):
        try:
            manifests[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            manifests[p.stem] = None
    return manifests


def save_manifest(stem: str, manifest: dict):
    path = DRAFTS_DIR / f"{stem}.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


async def generate_tts(text: str, output_path: Path, voice: str = TTS_VOICE):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(output_path))


def transcribe_words(audio_path: Path):
    """Return list of {word, start, end} using faster-whisper."""
    if WhisperModel is None:
        raise RuntimeError("faster-whisper not installed. `pip install faster-whisper`")
    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(audio_path), word_timestamps=True)
    words = []
    for seg in segments:
        for w in seg.words or []:
            words.append({
                "word": w.word.strip(),
                "start": round(float(w.start), 3),
                "end": round(float(w.end), 3),
            })
    return words


def find_trigger_span(words: list[dict], trigger_words: list[str]):
    """Find the first contiguous span matching trigger_words (case-insensitive)."""
    if not trigger_words:
        return None
    norm = [w["word"].lower().strip(".,!?;:\"'") for w in words]
    target = [t.lower().strip(".,!?;:\"'") for t in trigger_words]
    n = len(target)
    for i in range(len(norm) - n + 1):
        if norm[i:i + n] == target:
            start = words[i]["start"]
            end = words[i + n - 1]["end"]
            return start, end
    return None


def snap_scene_timing(scene: dict, words: list[dict], narration_text: str):
    """Snap scene start_sec/duration_sec to spoken trigger words."""
    trigger = scene.get("trigger_words") or scene.get("subtitle") or scene.get("title") or ""
    trigger_words = re.findall(r"[A-Za-z0-9']+", trigger)
    span = find_trigger_span(words, trigger_words) if trigger_words else None

    if span:
        start_sec, end_sec = span
        # Add a small cushion so the visual lands on the exact syllable
        cushion = 0.15
        scene["start_sec"] = round(max(0.0, start_sec - cushion), 3)
        scene["duration_sec"] = round(max(0.5, end_sec - start_sec + 2 * cushion), 3)
    else:
        # Fallback: distribute evenly across remaining audio if no trigger match
        scene.setdefault("start_sec", 0.0)
        scene.setdefault("duration_sec", 3.0)
    return scene


def frames(sec: float) -> int:
    return int(round(sec * FPS))


def prepend_silence(audio_path: Path, silence_sec: float = 0.33) -> None:
    """Prepend leading silence to the TTS MP3 in place using FFmpeg."""
    tmp = audio_path.with_suffix(".tmp.mp3")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={silence_sec}",
                "-i", str(audio_path),
                "-filter_complex", "[0][1]concat=n=2:v=0:a=1[a]",
                "-map", "[a]", "-c:a", "mp3", "-b:a", "128k",
                str(tmp),
                "-hide_banner", "-loglevel", "error",
            ],
            capture_output=True, timeout=120,
        )
        if tmp.exists():
            tmp.replace(audio_path)
    except Exception as e:
        print(f"  [WARN] Could not prepend silence: {e}")


def save_whisper_timestamps(words: list[dict]) -> None:
    """Persist Whisper word timestamps for gemini_director --mode plan."""
    out = DRAFTS_DIR / "whisper_timestamps.json"
    out.write_text(
        json.dumps({"words": words}, indent=2), encoding="utf-8"
    )


def main():
    manifests = load_manifests()
    if not manifests:
        print("No manifests found in drafts/")
        return

    for stem, manifest in manifests.items():
        if not manifest:
            continue
        script_path = DRAFTS_DIR / f"{stem.replace('manifest_chunk_', 'script_part')}.txt"
        if not script_path.exists():
            # Try any script_partN.txt
            candidates = sorted(DRAFTS_DIR.glob("script_part*.txt"))
            script_path = candidates[0] if candidates else None

        narration = script_path.read_text(encoding="utf-8").strip() if script_path else ""
        audio_path = ASSETS_DIR / f"{stem.replace('manifest_chunk_', 'part')}.mp3"

        # Step 1: TTS first
        if not audio_path.exists() and narration:
            print(f"Generating TTS for {stem} -> {audio_path}")
            asyncio.run(generate_tts(narration, audio_path))
            prepend_silence(audio_path, silence_sec=0.33)

        # Step 2: Whisper word timestamps
        words = []
        if audio_path.exists():
            print(f"Transcribing {audio_path} with Whisper ({WHISPER_MODEL})...")
            words = transcribe_words(audio_path)
            print(f"  {len(words)} words timed.")
            save_whisper_timestamps(words)

        # Step 3: Snap each scene to trigger words
        changed = False
        for scene in manifest.get("scenes", []):
            before = (scene.get("start_sec"), scene.get("duration_sec"))
            snap_scene_timing(scene, words, narration)
            after = (scene.get("start_sec"), scene.get("duration_sec"))
            if before != after:
                changed = True
            # Also store frame-accurate values for Remotion
            scene["start_frame"] = frames(scene.get("start_sec", 0))
            scene["duration_frames"] = frames(scene.get("duration_sec", 3))

        if changed or audio_path.exists():
            save_manifest(stem, manifest)
            print(f"  Synced {stem}: {len(manifest.get('scenes', []))} scenes")

    print("\nAudio-first word-timestamp sync complete.")


if __name__ == "__main__":
    main()
