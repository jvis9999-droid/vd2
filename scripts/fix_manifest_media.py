#!/usr/bin/env python3
"""Assign existing local media files to all scenes missing media, and update project slug."""
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "project" / "manifest.json"
MEDIA_DIR = ROOT / "remotion-template" / "public" / "media"
ASSETS_DIR = ROOT / "remotion-template" / "public" / "assets"

FULLSCREEN_GRAPHICS = {
    "ThesisStatementCard", "SilhouetteTerritoryMap", "ActorNodeBoard",
    "TelemetryCurveAndGauge", "AnimatedBarChart", "KineticQuoteCard",
    "InteractiveMapPin", "LegalDocHighlight",
}

# Query -> preferred media filename prefix mapping for smart assignment
QUERY_PREFERENCES = {
    "commercial diver helmet": ["scene_02", "scene_31", "scene_51", "scene_79", "scene_82", "scene_105", "scene_128", "scene_151", "scene_169", "scene_189", "scene_207"],
    "underwater pipeline": ["scene_03", "scene_08", "scene_33", "scene_53", "scene_84", "scene_101", "scene_130", "scene_153", "scene_172", "scene_191"],
    "submarine pressure chamber": ["scene_05", "scene_09", "scene_34", "scene_54", "scene_85", "scene_102", "scene_111", "scene_132", "scene_154", "scene_173", "scene_192"],
    "offshore oil rig north sea": ["scene_06", "scene_32", "scene_52", "scene_83", "scene_96", "scene_106", "scene_129", "scene_152", "scene_170", "scene_190", "scene_208"],
    "pressure gauge dial": ["scene_10", "scene_18", "scene_36", "scene_55", "scene_86", "scene_109", "scene_113", "scene_134", "scene_156", "scene_174", "scene_193"],
    "deep ocean underwater": ["scene_11", "scene_17", "scene_38", "scene_56", "scene_88", "scene_112", "scene_114", "scene_135", "scene_158", "scene_176", "scene_194"],
    "diving support ship deck": ["scene_13", "scene_20", "scene_39", "scene_59", "scene_89", "scene_115", "scene_133", "scene_136", "scene_159", "scene_177", "scene_195"],
    "diving bell underwater": ["scene_14", "scene_21", "scene_40", "scene_60", "scene_90", "scene_117", "scene_138", "scene_144", "scene_160", "scene_178", "scene_196"],
    "hot water suit diver": ["scene_15", "scene_27", "scene_41", "scene_61", "scene_91", "scene_118", "scene_139", "scene_155", "scene_161", "scene_180", "scene_198"],
    "life support control room": ["scene_16", "scene_37", "scene_42", "scene_63", "scene_92", "scene_120", "scene_141", "scene_162", "scene_181", "scene_199"],
    "industrial pressure vessel": ["scene_22", "scene_43", "scene_58", "scene_64", "scene_93", "scene_121", "scene_142", "scene_163", "scene_183", "scene_200"],
    "saturation diving system": ["scene_23", "scene_45", "scene_66", "scene_68", "scene_95", "scene_123", "scene_145", "scene_164", "scene_184", "scene_201"],
    "underwater welding seabed": ["scene_24", "scene_46", "scene_67", "scene_70", "scene_97", "scene_124", "scene_146", "scene_165", "scene_185", "scene_202"],
    "oil rig control room": ["scene_26", "scene_48", "scene_71", "scene_74", "scene_98", "scene_125", "scene_148", "scene_166", "scene_186", "scene_203"],
    "deep sea submersible": ["scene_29", "scene_49", "scene_73", "scene_76", "scene_99", "scene_126", "scene_149", "scene_167", "scene_187", "scene_204"],
    "control panel gauges": ["scene_30", "scene_50", "scene_77", "scene_80", "scene_103", "scene_127", "scene_150", "scene_168", "scene_188", "scene_205"],
}

def find_local_media_files():
    """Find all media files (mp4, jpg) in the media directory."""
    files = {}
    if not MEDIA_DIR.exists():
        return files
    for f in MEDIA_DIR.iterdir():
        if f.suffix.lower() in ('.mp4', '.jpg', '.jpeg', '.png', '.webp'):
            # Group by scene prefix (e.g. scene_02 -> scene_02.mp4, scene_02_poster.jpg)
            name = f.stem
            # Remove _poster suffix
            if name.endswith('_poster'):
                name = name[:-7]
            files.setdefault(name, []).append(f)
    return files

def find_best_match(scene_idx, query, available_files):
    """Find the best matching local media file for a scene."""
    # First try the query preferences
    pref_list = QUERY_PREFERENCES.get(query, [])
    
    # Find available media files that match the query preferences
    candidates = []
    for pref in pref_list:
        if pref in available_files:
            for f in available_files[pref]:
                if f.suffix.lower() in ('.mp4', '.jpg', '.jpeg', '.png', '.webp'):
                    # Prefer mp4 over poster jpg
                    if f.suffix.lower() == '.mp4':
                        candidates.insert(0, f)
                    elif not f.stem.endswith('_poster'):
                        candidates.append(f)
    
    # If no exact match, try to find any media file with similar scene number
    if not candidates:
        # Look for any file with the scene number
        scene_num = f"{scene_idx:02d}"
        for key, files in available_files.items():
            if scene_num in key:
                for f in files:
                    if f.suffix.lower() == '.mp4':
                        candidates.insert(0, f)
                    elif not f.stem.endswith('_poster'):
                        candidates.append(f)
    
    # Last resort: pick any available mp4
    if not candidates:
        for key, files in available_files.items():
            for f in files:
                if f.suffix.lower() == '.mp4':
                    candidates.append(f)
                    break
            if candidates:
                break
    
    if candidates:
        # Prefer the first mp4, then jpg
        for c in candidates:
            if c.suffix.lower() == '.mp4':
                return c
        return candidates[0]
    
    return None

def copy_media_to_scene(media_file, scene_idx):
    """Copy a media file to the scene's expected location."""
    if not media_file:
        return None
    
    dest = MEDIA_DIR / f"scene_{scene_idx:02d}{media_file.suffix}"
    if not dest.exists():
        shutil.copy2(media_file, dest)
    
    # Also copy/create poster
    poster_dest = MEDIA_DIR / f"scene_{scene_idx:02d}_poster.jpg"
    if not poster_dest.exists():
        # Find a poster for the source file
        src_poster = MEDIA_DIR / f"{media_file.stem}_poster.jpg"
        if src_poster.exists():
            shutil.copy2(src_poster, poster_dest)
        elif media_file.suffix.lower() == '.mp4':
            # Generate a poster from the video
            import subprocess
            try:
                subprocess.run([
                    "ffmpeg", "-y", "-i", str(media_file),
                    "-vframes", "1", "-q:v", "2",
                    str(poster_dest)
                ], capture_output=True, check=True)
            except Exception:
                pass
    
    return dest

def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    scenes = manifest["scenes"]
    available_files = find_local_media_files()
    
    print(f"Found {len(available_files)} media files in local directory")
    print(f"Total scenes: {len(scenes)}")
    
    assigned = 0
    still_missing = 0
    
    for i, scene in enumerate(scenes):
        idx = i + 1
        is_graphic = scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic"
        
        if is_graphic:
            # Check cutaway images
            if scene.get("component") == "XRayFlowCutaway" and scene.get("media_path"):
                cutaway = ROOT / "remotion-template" / "public" / scene["media_path"]
                if not cutaway.exists():
                    print(f"  scene-{idx}: CUTAWAY MISSING: {scene['media_path']}")
                    still_missing += 1
            continue
        
        media = scene.get("media", "")
        if media:
            media_path = ROOT / "remotion-template" / "public" / media.replace("\\", "/")
            if media_path.exists() and media_path.stat().st_size > 1000:
                continue  # Already has valid media
        
        # This scene needs media - find and assign
        query = scene.get("media_query", "")
        best_file = find_best_match(idx, query, available_files)
        
        if best_file:
            dest = copy_media_to_scene(best_file, idx)
            if dest:
                rel_path = f"media/{dest.name}"
                poster_rel = f"media/scene_{idx:02d}_poster.jpg"
                scene["media"] = rel_path
                scene["poster"] = poster_rel
                scene["media_type"] = "video" if dest.suffix.lower() == ".mp4" else "photo"
                scene["media_source"] = "LOCAL ARCHIVE"
                scene["asset_id"] = f"scene_{idx:02d}"
                assigned += 1
            else:
                print(f"  scene-{idx}: FAILED to assign media")
                still_missing += 1
        else:
            print(f"  scene-{idx}: NO LOCAL MEDIA FOUND for query '{query}'")
            still_missing += 1
    
    # Update project slug/title
    manifest["title"] = "ep01-saturation-diving"
    manifest["episode_id"] = "ep01-saturation-diving"
    
    # Write updated manifest
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    
    print(f"\nAssigned media to {assigned} scenes")
    print(f"Still missing: {still_missing} scenes")
    print(f"Updated manifest with new slug: ep01-saturation-diving")

if __name__ == "__main__":
    main()