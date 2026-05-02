"""
iCloud Drive Monitor - Flask Dashboard
Serves a real-time dashboard showing iCloud sync progress.
Run with: python app.py
"""

import os
import sys
import time
import json
import ctypes
import threading
from pathlib import Path
from datetime import datetime
from collections import deque
from flask import Flask, render_template, Response, jsonify
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# ── CONFIG ───────────────────────────────────────────────────────────────────
ICLOUD_PATH = r"C:\Users\khali\iCloudDrive"
PORT        = 5050

# Windows file attribute constants
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
FILE_ATTRIBUTE_RECALL_ON_OPEN        = 0x00040000
FILE_ATTRIBUTE_PINNED                = 0x00080000
FILE_ATTRIBUTE_OFFLINE               = 0x00001000

# ── FLASK APP ────────────────────────────────────────────────────────────────
app = Flask(__name__)

# ── SHARED STATE (thread-safe via lock) ──────────────────────────────────────
lock  = threading.Lock()
state = {
    "total":          0,
    "local_synced":   0,
    "cloud_only":     0,
    "pending":        0,
    "pinned":         0,
    "errors":         0,
    "scan_complete":  False,
    "upload_rate":    0.0,   # files/min observed
    "eta_minutes":    None,
    "started_at":     datetime.now().isoformat(),
}

# Recent events ring buffer (last 100)
recent_events = deque(maxlen=100)

# Upload rate tracking
rate_window = deque(maxlen=60)  # (timestamp, uploaded_count) pairs

# SSE clients
clients = []

# ── HELPERS ──────────────────────────────────────────────────────────────────
def get_attrs(path):
    attrs = ctypes.windll.kernel32.GetFileAttributesW(path)
    return 0 if attrs == 0xFFFFFFFF else attrs

def classify(attrs):
    if attrs & FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS: return "cloud_only"
    if attrs & FILE_ATTRIBUTE_OFFLINE:               return "cloud_only"
    if attrs & FILE_ATTRIBUTE_RECALL_ON_OPEN:        return "pending"
    if attrs & FILE_ATTRIBUTE_PINNED:                return "pinned"
    return "local_synced"

def get_state(path):
    try:
        return classify(get_attrs(path))
    except Exception:
        return "errors"

def ts():
    return datetime.now().strftime("%H:%M:%S")

def push_event(event_type, filepath, old_state, new_state):
    """Add event to ring buffer and notify SSE clients."""
    rel = os.path.relpath(filepath, ICLOUD_PATH)
    event = {
        "time":      ts(),
        "type":      event_type,
        "file":      rel,
        "old_state": old_state,
        "new_state": new_state,
    }
    recent_events.appendleft(event)
    broadcast(json.dumps({"type": "event", "data": event}))

def update_rate():
    """Recalculate upload rate and ETA."""
    with lock:
        uploaded = state["local_synced"] + state["pinned"]
        now = time.time()
        rate_window.append((now, uploaded))

        if len(rate_window) >= 2:
            t0, c0 = rate_window[0]
            t1, c1 = rate_window[-1]
            elapsed = t1 - t0
            if elapsed > 0:
                rate = (c1 - c0) / elapsed * 60  # files per minute
                state["upload_rate"] = round(rate, 1)
                pending = state["cloud_only"] + state["pending"]
                if rate > 0 and pending > 0:
                    state["eta_minutes"] = round(pending / rate, 1)
                else:
                    state["eta_minutes"] = None

def broadcast(data):
    """Send SSE data to all connected clients."""
    dead = []
    for q in clients:
        try:
            q.append(data)
        except Exception:
            dead.append(q)
    for q in dead:
        clients.remove(q)

def broadcast_state():
    """Broadcast current state snapshot to all clients."""
    with lock:
        snap = dict(state)
        snap["uploaded"] = snap["local_synced"] + snap["pinned"]
        snap["pct"] = round(snap["uploaded"] / snap["total"] * 100, 1) if snap["total"] > 0 else 0
    broadcast(json.dumps({"type": "state", "data": snap}))

# ── INITIAL SCAN ─────────────────────────────────────────────────────────────
def run_scan():
    root = ICLOUD_PATH
    counts = {"local_synced": 0, "cloud_only": 0, "pending": 0, "pinned": 0, "errors": 0}
    total  = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        for filename in filenames:
            filepath = os.path.join(dirpath, filename)
            s = get_state(filepath)
            counts[s] += 1
            total += 1

            if total % 500 == 0:
                with lock:
                    state.update(counts)
                    state["total"] = total
                broadcast_state()

    with lock:
        state.update(counts)
        state["total"]         = total
        state["scan_complete"] = True
    broadcast_state()

# ── FILE WATCHER ─────────────────────────────────────────────────────────────
class Handler(FileSystemEventHandler):
    def __init__(self):
        self._file_states = {}

    def _handle(self, event_type, filepath):
        if os.path.isdir(filepath): return
        new_s = get_state(filepath)
        old_s = self._file_states.get(filepath)
        if new_s == old_s: return

        with lock:
            if old_s and old_s in state:
                state[old_s] = max(0, state[old_s] - 1)
            if new_s in state:
                state[new_s] += 1
            if event_type == "created":
                state["total"] += 1

        self._file_states[filepath] = new_s
        push_event(event_type, filepath, old_s, new_s)
        update_rate()
        broadcast_state()

    def on_created(self,  e): self._handle("created",  e.src_path)
    def on_modified(self, e): self._handle("modified", e.src_path)
    def on_moved(self,    e): self._handle("moved",    e.dest_path)
    def on_deleted(self,  e):
        if os.path.isdir(e.src_path): return
        old_s = self._file_states.pop(e.src_path, "local_synced")
        with lock:
            if old_s in state: state[old_s] = max(0, state[old_s] - 1)
            state["total"] = max(0, state["total"] - 1)
        push_event("deleted", e.src_path, old_s, None)
        broadcast_state()

# ── ROUTES ───────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html", icloud_path=ICLOUD_PATH)

@app.route("/api/state")
def api_state():
    with lock:
        snap = dict(state)
    snap["uploaded"] = snap["local_synced"] + snap["pinned"]
    snap["pct"] = round(snap["uploaded"] / snap["total"] * 100, 1) if snap["total"] > 0 else 0
    snap["events"] = list(recent_events)[:20]
    return jsonify(snap)

@app.route("/stream")
def stream():
    """SSE endpoint — pushes state updates to the browser."""
    q = deque(maxlen=50)
    clients.append(q)

    def generate():
        # Send current state immediately on connect
        with lock:
            snap = dict(state)
        snap["uploaded"] = snap["local_synced"] + snap["pinned"]
        snap["pct"] = round(snap["uploaded"] / snap["total"] * 100, 1) if snap["total"] > 0 else 0
        yield f"data: {json.dumps({'type': 'state', 'data': snap})}\n\n"

        while True:
            if q:
                yield f"data: {q.popleft()}\n\n"
            else:
                yield ": ping\n\n"
            time.sleep(0.5)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

# ── STARTUP ──────────────────────────────────────────────────────────────────
def start_background():
    # Scan in background thread
    scan_thread = threading.Thread(target=run_scan, daemon=True)
    scan_thread.start()

    # File watcher
    handler  = Handler()
    observer = Observer()
    observer.schedule(handler, ICLOUD_PATH, recursive=True)
    observer.daemon = True
    observer.start()

if __name__ == "__main__":
    if not Path(ICLOUD_PATH).exists():
        print(f"ERROR: iCloud path not found: {ICLOUD_PATH}")
        sys.exit(1)

    print(f"\n{'='*52}")
    print(f"  iCloud Drive Monitor")
    print(f"{'='*52}")
    print(f"  Watching : {ICLOUD_PATH}")
    print(f"  Dashboard: http://localhost:{PORT}")
    print(f"{'='*52}\n")

    import webbrowser
    threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()

    start_background()
    app.run(port=PORT, debug=False, threaded=True)
