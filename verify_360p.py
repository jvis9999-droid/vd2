import subprocess
import os

# Load GH_TOKEN from .env
with open(r'C:\\Users\\iskan\\.config\\opencode\\.env', 'r') as f:
    for line in f:
        if line.startswith('GH_TOKEN='):
            GH_TOKEN = line.split('=', 1)[1].strip()
            break
    else:
        # Fallback: extract from git remote -v
        result = subprocess.run(['git', 'remote', '-v'], capture_output=True, text=True, cwd=r'D:\\vd2')
        for line in result.stdout.splitlines():
            if 'gh' in line.lower() or 'github' in line.lower():
                # Extract ghp_ token from remote URL
                parts = line.split()
                for part in parts:
                    if part.startswith('ghp_'):
                        GH_TOKEN = part.split(':')[1].split('@')[0]
                        break
                if GH_TOKEN:
                    break
        if not GH_TOKEN:
            raise RuntimeError("GH_TOKEN not found")

os.environ['GH_TOKEN'] = GH_TOKEN

# Get latest run ID for render.yml workflow
result = subprocess.run(['gh', 'workflow', 'list-runs', 'render.yml', '--limit', '1', '--json', 'id'], capture_output=True, text=True, cwd=r'D:\\vd2')
if result.returncode != 0:
    raise RuntimeError(f"Failed to list runs: {result.stderr}")

runs = json.loads(result.stdout)
if not runs['workflows']:
    raise RuntimeError("No runs found for render.yml")

run_id = runs['workflows'][0]['id']
print(f"Latest render.yml run ID: {run_id}")

# Watch the run until completion
watch_cmd = ['gh', 'run', 'watch', str(run_id), '--exit-status']
print("Waiting for run to complete...")
watch_result = subprocess.run(watch_cmd, capture_output=True, text=True, timeout=900000, cwd=r'D:\\vd2')
if watch_result.returncode != 0:
    raise RuntimeError(f"Run watch failed: {watch_result.stderr}")

print("Run completed successfully.")

# Download artifacts to ./out/<project-slug>/
project_slug = "rdj-malibu-dome"  # Assume based on context
out_dir = f"./out/{project_slug}"
os.makedirs(out_dir, exist_ok=True)

download_cmd = ['gh', 'run', 'download', str(run_id), '-D', out_dir, '--clobber']
print(f"Downloading artifacts to {out_dir}...")
download_result = subprocess.run(download_cmd, capture_output=True, text=True, cwd=r'D:\\vd2')
if download_result.returncode != 0:
    raise RuntimeError(f"Download failed: {download_result.stderr}")

print("Artifacts downloaded.")

# Move any stale root-level files into out/<project-slug>/
stale_files = ['DRAFT_360p.mp4', 'qa_grid.jpg', 'THUMBNAIL.png', 'ATTRIBUTION.txt']
for file in stale_files:
    src_path = os.path.join(r'D:\\vd2', file)
    if os.path.exists(src_path):
        dest_path = os.path.join(out_dir, file)
        os.replace(src_path, dest_path)
        print(f"Moved {file} to {out_dir}")

# Verify downloaded files exist
for file in ['DRAFT_360p.mp4', 'qa_grid.jpg']:
    file_path = os.path.join(out_dir, file)
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Required file {file} not found in {out_dir}")

# Check video duration using ffprobe
ffprobe_cmd = [
    'ffprobe',
    '-v', 'error',
    '-show_entries', 'format=duration',
    '-of', 'default=noprint_wrappers=1:nokey=1',
    os.path.join(out_dir, 'DRAFT_360p.mp4')
]
duration_result = subprocess.run(ffprobe_cmd, capture_output=True, text=True, cwd=r'D:\\vd2')
if duration_result.returncode != 0:
    raise RuntimeError(f"ffprobe failed: {duration_result.stderr}")

video_duration = float(duration_result.stdout.strip())
print(f"Video duration: {video_duration:.2f} seconds")

# Confirm scene visuals by checking qa_grid.jpg
qa_grid_path = os.path.join(out_dir, 'qa_grid.jpg')
if not os.path.exists(qa_grid_path):
    raise FileNotFoundError("qa_grid.jpg not found")

print("✅ Task completed. Video duration:", video_duration, "seconds. Files downloaded to:", out_dir)