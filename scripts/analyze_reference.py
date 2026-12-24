#!/usr/bin/env python3
"""
Analyze reference video using Gemini File API.
Extracts pacing, media ratios, overlay styles, and cut cadence.
"""
import os
import sys
import time
import json
from pathlib import Path
from google import genai
from google.genai import types

# Load API key from .env
def load_api_key():
    env_path = Path(__file__).parent.parent / ".env"
    if not env_path.exists():
        raise FileNotFoundError(f".env not found at {env_path}")
    
    with open(env_path) as f:
        for line in f:
            if line.startswith("GEMINI_API_KEY"):
                key = line.split("=", 1)[1].strip()
                if key:
                    return key
    raise ValueError("GEMINI_API_KEY not found in .env")

def wait_for_active(client, file_obj, max_wait=300):
    """Wait for file to reach ACTIVE state."""
    waited = 0
    while waited < max_wait:
        file_info = client.files.get(name=file_obj.name)
        if file_info.state == types.FileState.ACTIVE:
            return True
        elif file_info.state == types.FileState.FAILED:
            raise RuntimeError(f"File processing failed: {file_obj.name}")
        time.sleep(5)
        waited += 5
    raise TimeoutError(f"File did not become active within {max_wait}s")

def analyze_video(client, video_path, output_file):
    """Upload video, analyze with Gemini, extract style guidelines."""
    
    api_key = load_api_key()
    client = genai.Client(api_key=api_key)
    
    # Create temp copy with ASCII-safe name to avoid httpx2 encoding issues
    import shutil
    import tempfile
    
    temp_dir = tempfile.mkdtemp()
    temp_video = Path(temp_dir) / "reference_video.mp4"
    shutil.copy2(video_path, temp_video)
    
    print(f"Uploading {temp_video}...")
    uploaded_file = client.files.upload(file=str(temp_video))
    print(f"Uploaded: {uploaded_file.name}")
    
    try:
        print("Waiting for file to become ACTIVE...")
        wait_for_active(client, uploaded_file)
        print("File is ACTIVE, analyzing...")
        
        # Prompt for detailed style analysis
        prompt = """Analyze this reference video for documentary production guidelines. Extract:

1. **Scene cut cadence**: Average shot duration, cut rhythm (fast/slow/variable), typical shot length range in seconds
2. **Media ratio**: Estimate percentage of real archival/on-board footage vs. 2D/3D cutaway animations (hull diagrams, schematics, cutaway views)
3. **Overlay & callout style**: 
   - Numeric badges (e.g., "2013", "9 d", "159 d", "30 L/h", "≈ 4 m", "140°W")
   - Typography style (size, weight, color, positioning)
   - Minimal-text HUD approach
4. **Map trajectory graphics**: Map types, animation style, geographic callout patterns
5. **Pacing rules**: Cut frequency, transition types, buffer patterns between real media and graphics

Output a JSON object with keys:
- cut_cadence: {"avg_duration_sec": float, "range_sec": [min, max], "rhythm": "fast|medium|slow|variable"}
- media_ratio: {"real_footage_pct": int, "animation_pct": int, "overlay_pct": int}
- numeric_overlays: {"style": string, "examples": [string], "typography": string}
- map_graphics: {"type": string, "style": string, "patterns": [string]}
- pacing_rules: {"cuts_per_minute": int, "transitions": [string], "buffer_pattern": string}
- summary_guidelines: string (1-2 paragraphs of actionable production guidelines)
"""
        
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                types.Part.from_uri(
                    file_uri=uploaded_file.uri,
                    mime_type=uploaded_file.mime_type
                ),
                prompt
            ],
            config=types.GenerateContentConfig(
                temperature=0.3,
                max_output_tokens=2048
            )
        )
        
        print("\n=== Analysis Results ===\n")
        print(response.text)
        
        # Append to STYLE_BLUEPRINT.md
        blueprint_path = Path(__file__).parent.parent / "STYLE_BLUEPRINT.md"
        with open(blueprint_path, "a", encoding="utf-8") as f:
            f.write("\n\n---\n\n")
            f.write("## 10. REFERENCE VIDEO ANALYSIS\n\n")
            f.write(response.text)
        
        print(f"\n✓ Results appended to {blueprint_path}")
        
    finally:
        print(f"\nCleaning up remote file: {uploaded_file.name}")
        client.files.delete(name=uploaded_file.name)
        print("✓ File deleted from Gemini servers")
        
        # Clean up temp file
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)

if __name__ == "__main__":
    # Find video in reference/
    ref_dir = Path(__file__).parent.parent / "reference"
    videos = list(ref_dir.glob("*.mp4"))
    
    if not videos:
        print(f"No .mp4 files found in {ref_dir}")
        sys.exit(1)
    
    video_path = videos[0]  # Use first video
    print(f"Found reference video: {video_path.name}")
    
    try:
        client = genai.Client(api_key=load_api_key())
        analyze_video(client, video_path, "STYLE_BLUEPRINT_ANALYSIS.md")
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
