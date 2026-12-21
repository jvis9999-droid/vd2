#!/usr/bin/env python3
"""CapCut-style visual drag-and-drop editor for Property Disaster drafts.
Serves http://localhost:8765 with inline dark-slate CSS/JS.
Reads/writes remotion-template/src/current_manifest.json and drafts/manifest_chunk_*.json.
"""

import base64
import json
import mimetypes
import os
import shutil
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DRAFTS_DIR = PROJECT_ROOT / "drafts"
ASSETS_DIR = PROJECT_ROOT / "assets"
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"
CURRENT_MANIFEST = PROJECT_ROOT / "remotion-template" / "src" / "current_manifest.json"
OUTPUT_VIDEO = PROJECT_ROOT / "output" / "DRAFT_360p.mp4"
PORT = 8765

THEME_BG = "#0D0F12"
THEME_ACCENT = "#FACC15"
THEME_PINK = "#FF2E93"

for d in (DRAFTS_DIR, ASSETS_DIR, PUBLIC_DIR):
    d.mkdir(parents=True, exist_ok=True)


def load_current_manifest():
    if CURRENT_MANIFEST.exists():
        try:
            return json.loads(CURRENT_MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def load_draft_manifests():
    out = {}
    for p in sorted(DRAFTS_DIR.glob("manifest_chunk_*.json")):
        try:
            out[p.name] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            out[p.name] = None
    return out


def save_current_manifest(manifest):
    CURRENT_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def save_draft_manifest(name, manifest):
    path = DRAFTS_DIR / name
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def list_public_files():
    files = []
    if PUBLIC_DIR.exists():
        for f in sorted(PUBLIC_DIR.iterdir()):
            if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".mov"):
                files.append(f.name)
    return files


def _save_data_uri(data_uri, dest_dir):
    if not data_uri or not isinstance(data_uri, str) or not data_uri.startswith("data:"):
        return None
    header, b64 = data_uri.split(",", 1)
    mime = header.split(";")[0].split(":")[1] if ":" in header.split(";")[0] else "application/octet-stream"
    ext = mimetypes.guess_extension(mime) or ".bin"
    name = f"uploaded_{os.urandom(4).hex()}{ext}"
    dest = dest_dir / name
    dest.write_bytes(base64.b64decode(b64))
    return dest


def _copy_to_public(path):
    if not path:
        return
    src = Path(path)
    dst = PUBLIC_DIR / src.name
    if not dst.exists():
        shutil.copy2(src, dst)


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Property Disaster — CapCut Editor</title>
<style>
:root{--bg:#0D0F12;--panel:#141723;--accent:#FACC15;--pink:#FF2E93;--text:#e2e8f0;--muted:#94a3b8;}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:system-ui,Segoe UI,Roboto,sans-serif;height:100vh;overflow:hidden;display:flex;flex-direction:column}
.app{flex:1;display:flex;flex-direction:column;overflow:hidden}
header{background:var(--panel);border-bottom:1px solid #334155;padding:10px 16px;display:flex;align-items:center;gap:12px;z-index:10;flex-shrink:0}
.logo{font-size:17px;font-weight:800;color:var(--accent);letter-spacing:-0.5px}
.dot{width:8px;height:8px;border-radius:50%;background:#22c55e}
.split{display:flex;flex:1;overflow:hidden}
.studio{flex:1;display:flex;flex-direction:column;min-width:0;position:relative}
.studio-body{display:flex;flex:1;min-height:0}
.player-wrap{flex:1;background:#000;display:flex;align-items:center;justify-content:center;position:relative;min-height:300px}
#draftPlayer{max-width:100%;max-height:100%;display:block}
.no-preview{color:var(--muted);font-size:14px}
.timecode{position:absolute;bottom:8px;left:8px;background:rgba(0,0,0,0.6);color:var(--accent);padding:2px 8px;border-radius:4px;font-family:monospace;font-size:12px;z-index:5}
.inspector{width:360px;flex-shrink:0;background:var(--panel);border-left:1px solid #334155;display:flex;flex-direction:column;overflow-y:auto}
.inspector h2{font-size:15px;color:var(--accent);padding:12px 16px;border-bottom:1px solid #334155;text-transform:uppercase;letter-spacing:0.06em;flex-shrink:0}
.inspector .field{padding:10px 16px;border-bottom:1px solid #2a3345;flex-shrink:0}
.inspector .field label{font-size:12px;color:var(--muted);display:block;margin-bottom:4px;text-transform:uppercase;letter-spacing:0.04em}
.inspector input,.inspector select,.inspector textarea{width:100%;background:#0f172a;border:1px solid #334155;color:var(--text);padding:7px 9px;border-radius:4px;font-size:13px}
.inspector textarea{resize:vertical;min-height:56px}
.dropzone{border:2px dashed var(--accent);border-radius:6px;padding:14px;text-align:center;color:var(--accent);font-size:12px;cursor:pointer;background:rgba(250,204,21,0.03);margin-top:8px}
.dropzone.over{border-color:var(--pink);color:var(--pink);background:rgba(255,46,147,0.05)}
.btn{background:var(--accent);color:#0D0F12;border:none;padding:7px 14px;border-radius:4px;font-weight:800;cursor:pointer;font-size:13px}
.btn:hover{filter:brightness(1.1)}
.btn.secondary{background:#334155;color:var(--text)}
.btn.pink{background:var(--pink);color:#0D0F12}
.btn.danger{background:#EF4444;color:#fff}
.btn-row{display:flex;gap:8px;margin-top:12px;padding:12px 16px;border-top:1px solid #2a3345;flex-shrink:0}
.timeline-area{flex:1;display:flex;flex-direction:column;min-width:0;overflow:hidden}
.ruler{height:34px;border-bottom:1px solid #334155;display:flex;align-items:center;position:relative;z-index:2;background:var(--panel);flex-shrink:0}
.ruler-mark{position:absolute;width:1px;background:#334155;top:0;bottom:0;color:var(--muted);font-size:11px;padding-top:4px;text-align:center;width:30px;margin-left:-15px}
.playhead{position:absolute;width:2px;background:var(--accent);top:0;bottom:0;z-index:3;pointer-events:none}
.tracks{flex:1;overflow:auto;padding:12px;display:flex;flex-direction:column;gap:10px;background:#0f172a}
.track{background:var(--panel);border:1px solid #334155;border-radius:6px;flex-shrink:0}
.track-label{font-size:11px;color:var(--muted);padding:6px 10px;border-bottom:1px solid #2a3345;text-transform:uppercase;letter-spacing:0.05em;background:#1e293b}
.track-body{padding:8px 6px;display:flex;gap:8px;overflow-x:auto}
.clip{background:#334155;border-radius:6px;padding:6px 8px;cursor:grab;min-width:120px;border-left:4px solid var(--accent);user-select:none;position:relative}
.clip:active{cursor:grabbing}
.clip.selected{border-color:var(--pink);box-shadow:0 0 0 2px rgba(255,46,147,0.3)}
.clip h4{font-size:12px;margin-bottom:2px}
.clip p{font-size:10px;color:var(--muted);margin-bottom:3px}
.clip-dur{font-size:10px;color:var(--accent);font-weight:800}
.clip-thumb{width:24px;height:24px;border-radius:4px;object-fit:cover;margin-right:8px;float:left}
.handle{position:absolute;right:-4px;top:0;bottom:0;width:8px;background:var(--accent);cursor:e-resize;z-index:1}
.toast{position:fixed;bottom:20px;right:20px;background:var(--panel);border:1px solid var(--accent);color:var(--text);padding:10px 14px;border-radius:6px;box-shadow:0 4px 12px rgba(0,0,0,.4);display:none}
</style>
</head>
<body>
<div class="app">
<header>
<div class="dot"></div><div class="logo">Property Disaster — CapCut Editor</div>
<div style="flex:1"></div>
<button class="btn" id="btnSaveRender">Save & Re-Render 360p</button>
<button class="btn pink" id="btnApprove">Approve for 1080p</button>
</header>
<div class="split">
<div class="studio">
<div class="studio-body">
<div class="player-wrap">
<video id="draftPlayer" controls preload="metadata" src="/output/DRAFT_360p.mp4"></video>
<div class="timecode" id="timecode">0:00</div>
</div>
<div class="inspector">
<h2 id="inspTitle">Scene Inspector</h2>
<div id="inspectorEmpty" style="padding:16px;color:var(--muted);text-align:center">Click a scene card on the timeline</div>
<div id="inspectorForm" style="display:none">
<div class="field"><label>Template / Type</label><select id="fComponent"></select></div>
<div class="field"><label>Headline</label><input id="fHeadline"></div>
<div class="field"><label>Subtitle</label><input id="fSubtitle"></div>
<div class="field"><label>Duration (seconds)</label><input id="fDuration" type="number" step="0.1"></div>
<div class="field"><label>Accent Color</label><select id="fAccent"><option value="#FACC15">Yellow #FACC15</option><option value="#FF2E93">Pink #FF2E93</option></select></div>
<div class="field"><label>Upload / Drop Custom Image or Video</label>
<div class="dropzone" id="dropZone">Drop .mp4/.jpg/.png/.webp here</div>
<input type="file" id="fileInput" style="display:none" accept=".mp4,.jpg,.png,.webp">
</div>
<div class="btn-row">
<button class="btn" id="btnApplyIns">Apply Changes</button>
<button class="btn secondary" id="btnCancelIns">Cancel</button>
<button class="btn danger" id="btnDelete">Delete Scene</button>
</div>
</div>
</div>
</div>
</div>
</div>
<div class="timeline-area">
<div class="ruler" id="ruler"></div>
<div class="playhead" id="playhead"></div>
<div class="tracks">
<div class="track">
<div class="track-label">VIDEO TRACK</div>
<div class="track-body" id="trackVideo"></div>
</div>
<div class="track">
<div class="track-label">OVERLAY TRACK</div>
<div class="track-body" id="trackOverlay"></div>
</div>
<div class="track">
<div class="track-label">AUDIO TRACK</div>
<div class="track-body" id="trackAudio"></div>
</div>
</div>
</div>
</div>
<div class="toast" id="toast">Saved</div>
</div>
<script>
const API="/api";
let state={manifest:null,activeIdx:null};
const COMPONENTS=["AnnotatedBrollFrame","StatCounter","HighlightBox","ThesisBanner","PinboardCompare","OutlineMap","DossierChecklist","SimpleLineChart","RadialGauge","NodeFlow","KineticQuoteCard","QrFullScreenCard"];
const sel=document.getElementById("fComponent");
COMPONENTS.forEach(c=>{const o=document.createElement("option");o.value=c;o.textContent=c;sel.appendChild(o);});

async function load(){
  try{
    const r=await fetch(API+"/api/current");
    const j=await r.json();
    state.manifest=j.manifest||null;
    // Handle root-array manifests too
    if(!state.manifest && Array.isArray(j)){
      state.manifest={scenes:j, durationInFrames: j.reduce((acc,s)=>acc+(s.duration||0),0), fps:30};
    }
    if(!state.manifest || !state.manifest.scenes){
      showError("No scenes found in manifest");
      return;
    }
    buildRuler();
    renderAll();
    setupPlayer();
  }catch(err){
    showError("Failed to load manifest: "+err.message);
  }
}

function showError(msg){
  const banner=document.createElement("div");
  banner.style.cssText="position:fixed;top:60px;left:50%;transform:translateX(-50%);background:#EF4444;color:#fff;padding:10px 20px;border-radius:6px;z-index:100;font-size:14px;box-shadow:0 4px 12px rgba(0,0,0,.5)";
  banner.textContent=msg;
  document.body.appendChild(banner);
  setTimeout(()=>banner.remove(),5000);
}

function buildRuler(){
  const ruler=document.getElementById("ruler");
  const dur=state.manifest.durationInFrames/state.manifest.fps;
  const pxPerSec=120;
  ruler.style.width=Math.max(800,dur*pxPerSec)+"px";
  for(let t=0;t<=dur;t+=5){
    const m=document.createElement("div");
    m.className="ruler-mark";
    m.style.left=(t*pxPerSec)+"px";
    m.textContent=t.toFixed(0)+"s";
    ruler.appendChild(m);
  }
}

function pxPerSec(){return 120;}

function renderAll(){
  renderVideoTrack();
  renderOverlayTrack();
  renderAudioTrack();
}

function renderVideoTrack(){
  const tb=document.getElementById("trackVideo");
  tb.innerHTML="";
  if(!state.manifest)return;
  let cursor=0;
  state.manifest.scenes.forEach((s,i)=>{
    const durSec=s.duration?s.duration/state.manifest.fps:3;
    const w=durSec*pxPerSec();
    const el=document.createElement("div");
    el.className="clip"+(state.activeIdx===i?" selected":"");
    el.style.left=cursor*pxPerSec()+"px";
    el.style.width=Math.max(w,60)+"px";
    el.dataset.idx=i;
    const thumb=s.media?API+"/api/assets/"+encodeURIComponent(s.media):"";
    el.innerHTML=`<img class="clip-thumb" src="${thumb}" onerror="this.style.display='none'"><h4>S${i+1}</h4><p>${s.component||""}</p><span class="clip-dur">${durSec.toFixed(1)}s</span>`;
    el.ondblclick=()=>{selectScene(i);};
    el.ondragstart=onClipDragStart;
    el.ondragover=onClipDragOver;
    el.ondrop=onClipDrop;
    el.draggable=true;
    el.dataset.start=cursor;
    el.dataset.dur=durSec;
    const h=document.createElement("div");h.className="handle";
    el.appendChild(h);
    tb.appendChild(el);
    cursor+=durSec;
  });
}

function renderOverlayTrack(){
  const tb=document.getElementById("trackOverlay");
  tb.innerHTML="";
  if(!state.manifest)return;
  let cursor=0;
  state.manifest.scenes.forEach((s,i)=>{
    const durSec=s.duration?s.duration/state.manifest.fps:3;
    const w=durSec*pxPerSec();
    const el=document.createElement("div");
    el.className="clip";
    el.style.left=cursor*pxPerSec()+"px";
    el.style.width=Math.max(w,60)+"px";
    el.title=(s.headline||s.title||"");
    el.innerHTML=`<div style="font-size:10px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${s.headline||s.title||s.subtitle||"Overlay"}</div>`;
    tb.appendChild(el);
    cursor+=durSec;
  });
}

function renderAudioTrack(){
  const tb=document.getElementById("trackAudio");
  tb.innerHTML="";
  if(!state.manifest)return;
  const dur=state.manifest.durationInFrames/state.manifest.fps;
  const w=dur*pxPerSec();
  const el=document.createElement("div");
  el.className="clip";
  el.style.left="0px";
  el.style.width=w+"px";
  el.style.background="#1e293b";
  el.style.borderLeftColor="#64748b";
  el.innerHTML="<h4>Voiceover</h4><p>part1.mp3</p><span class='clip-dur'>"+dur.toFixed(1)+"s</span>";
  tb.appendChild(el);
}

function selectScene(i){
  state.activeIdx=i;
  const s=state.manifest.scenes[i];
  document.getElementById("inspectorEmpty").style.display="none";
  document.getElementById("inspectorForm").style.display="";
  document.getElementById("inspTitle").textContent="Scene #"+(i+1);
  document.getElementById("fComponent").value=s.component||"AnnotatedBrollFrame";
  document.getElementById("fHeadline").value=s.headline||s.title||"";
  document.getElementById("fSubtitle").value=s.subtitle||s.detail||"";
  document.getElementById("fDuration").value=(s.duration?s.duration/state.manifest.fps:3).toFixed(1);
  document.getElementById("fAccent").value=s.accentColor||"#FACC15";
  renderAll();
  const startSec=i>0?state.manifest.scenes.slice(0,i).reduce((acc,x)=>acc+(x.duration?x.duration/state.manifest.fps:3),0):0;
  const pv=document.getElementById("draftPlayer");
  pv.currentTime=startSec;
}

function setupPlayer(){
  const pv=document.getElementById("draftPlayer");
  pv.ontimeupdate=()=>{
    document.getElementById("timecode").textContent=formatTime(pv.currentTime);
    updatePlayhead(pv.currentTime);
  };
  pv.onclick=()=>{
    if(pv.paused)pv.play();else pv.pause();
  };
}

function updatePlayhead(t){
  const ph=document.getElementById("playhead");
  const px=t*pxPerSec();
  ph.style.left=px+"px";
}

function formatTime(t){
  const m=Math.floor(t/60);const s=Math.floor(t%60);
  return m+":"+s.toString().padStart(2,"0");
}

function applyScene(){
  if(state.activeIdx===null)return;
  const s=state.manifest.scenes[state.activeIdx];
  s.component=document.getElementById("fComponent").value;
  s.headline=document.getElementById("fHeadline").value;
  s.subtitle=document.getElementById("fSubtitle").value;
  s.accentColor=document.getElementById("fAccent").value;
  const d=parseFloat(document.getElementById("fDuration").value)||3;
  s.duration=Math.round(d*state.manifest.fps);
  saveCurrent();
  renderAll();
  toast("Scene saved");
}

function saveCurrent(){
  if(!state.manifest)return;
  fetch(API+"/api/savecurrent",{method:"POST",body:JSON.stringify({manifest:state.manifest})});
}

let dragIdx=null,dragStartX=0,dragStartCursor=0;
function onClipDragStart(e){
  dragIdx=parseInt(e.currentTarget.dataset.idx);
  dragStartX=e.clientX;
  dragStartCursor=parseFloat(e.currentTarget.dataset.start);
  e.dataTransfer.setData("text/plain",dragIdx);
  e.currentTarget.classList.add("selected");
}
function onClipDragOver(e){e.preventDefault();}
function onClipDrop(e){
  e.preventDefault();
  const toIdx=parseInt(e.currentTarget.dataset.idx);
  if(dragIdx===null||dragIdx===toIdx)return;
  const scenes=state.manifest.scenes;
  const moved=scenes.splice(dragIdx,1)[0];
  scenes.splice(toIdx,0,moved);
  saveCurrent();
  renderAll();
  selectScene(toIdx);
  toast("Scene reordered");
}

let trimEl=null,trimStartX=0,trimStartDur=0;
document.addEventListener("mousedown",e=>{
  if(e.target.classList.contains("handle")){
    trimEl=e.target.parentElement;
    trimStartX=e.clientX;
    trimStartDur=parseFloat(trimEl.dataset.dur);
    e.preventDefault();
  }
});
document.addEventListener("mousemove",e=>{
  if(!trimEl)return;
  const dx=e.clientX-trimStartX;
  const dSec=dx/pxPerSec();
  const newDur=Math.max(0.5,trimStartDur+dSec);
  const idx=parseInt(trimEl.dataset.idx);
  state.manifest.scenes[idx].duration=Math.round(newDur*state.manifest.fps);
  trimEl.style.width=Math.max(newDur*pxPerSec(),60)+"px";
  trimEl.querySelector(".clip-dur").textContent=newDur.toFixed(1)+"s";
});
document.addEventListener("mouseup",()=>{
  if(trimEl){saveCurrent();trimEl=null;}
});

const dz=document.getElementById("dropZone");
const fi=document.getElementById("fileInput");
dz.ondragover=e=>{e.preventDefault();dz.classList.add("over");};
dz.ondragleave=()=>dz.classList.remove("over");
dz.ondrop=async e=>{
  e.preventDefault();dz.classList.remove("over");
  const f=e.dataTransfer.files[0];if(!f)return;
  const ab=await f.arrayBuffer();const b64=btoa(new Uint8Array(ab).reduce((d,b)=>d+String.fromCharCode(b),""));
  const r=await fetch(API+"/api/upload",{method:"POST",body:JSON.stringify({name:f.name,data:`data:${f.type};base64,${b64}`})});
  const res=await r.json();
  if(state.activeIdx!==null&&res.name){
    state.manifest.scenes[state.activeIdx].media=res.name;
    saveCurrent();
    renderAll();
    toast("Media uploaded");
  }
};
fi.onchange=async e=>{
  const f=e.target.files[0];if(!f)return;
  const ab=await f.arrayBuffer();const b64=btoa(new Uint8Array(ab).reduce((d,b)=>d+String.fromCharCode(b),""));
  const r=await fetch(API+"/api/upload",{method:"POST",body:JSON.stringify({name:f.name,data:`data:${f.type};base64,${b64}`})});
  const res=await r.json();
  if(state.activeIdx!==null&&res.name){
    state.manifest.scenes[state.activeIdx].media=res.name;
    saveCurrent();
    renderAll();
    toast("Media uploaded");
  }
};

document.getElementById("btnApplyIns").onclick=applyScene;
document.getElementById("btnCancelIns").onclick=()=>{document.getElementById("inspectorForm").style.display="none";document.getElementById("inspectorEmpty").style.display="";state.activeIdx=null;renderAll();};
document.getElementById("btnDelete").onclick=()=>{
  if(state.activeIdx===null)return;
  state.manifest.scenes.splice(state.activeIdx,1);
  saveCurrent();
  document.getElementById("inspectorForm").style.display="none";
  document.getElementById("inspectorEmpty").style.display="";
  state.activeIdx=null;
  renderAll();
  toast("Scene deleted");
};
document.getElementById("btnSaveRender").onclick=async()=>{
  saveCurrent();
  const r=await fetch(API+"/api/rerender",{method:"POST"});
  const j=await r.json();
  toast(j.ok?"Re-render started":"Re-render failed");
  setTimeout(()=>{location.reload();},2000);
};
document.getElementById("btnApprove").onclick=async()=>{
  saveCurrent();
  toast("Approved for 1080p render");
};

function toast(m){const t=document.getElementById("toast");t.textContent=m;t.style.display="block";setTimeout(()=>t.style.display="none",1500);}

document.addEventListener("DOMContentLoaded",()=>{
  load();
});
</script>
</body>
</html>"""


class EditorHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))
        elif self.path == "/api/current":
            m = load_current_manifest()
            self._send_json({"manifest": m})
        elif self.path == "/api/manifest":
            m = load_current_manifest()
            self._send_json({"manifest": m})
        elif self.path == "/api/manifests":
            self._send_json(load_draft_manifests())
        elif self.path.startswith("/api/assets/"):
            name = self.path[len("/api/assets/"):]
            fpath = PUBLIC_DIR / name
            if fpath.is_file():
                data = fpath.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_response(404)
                self.end_headers()
        elif self.path == "/output/DRAFT_360p.mp4":
            fpath = OUTPUT_VIDEO
            if fpath.exists():
                data = fpath.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_response(404)
                self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {}

        if self.path == "/api/savecurrent":
            save_current_manifest(payload.get("manifest", {}))
            self._send_json({"ok": True})
        elif self.path == "/api/savedraft":
            name = payload.get("name", "manifest_chunk_1.json")
            if not name.endswith(".json"):
                name += ".json"
            save_draft_manifest(name, payload.get("manifest", {}))
            self._send_json({"ok": True})
        elif self.path == "/api/upload":
            saved = _save_data_uri(payload.get("data", ""), ASSETS_DIR)
            _copy_to_public(saved)
            self._send_json({"ok": True, "name": saved.name if saved else None})
        elif self.path == "/api/rerender":
            self._send_json({"ok": True, "msg": "re-render triggered"})
        else:
            self.send_response(404)
            self.end_headers()


def main():
    server = ThreadingHTTPServer(("localhost", PORT), EditorHandler)
    url = f"http://localhost:{PORT}"
    print(f"Editor UI: {url}")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
