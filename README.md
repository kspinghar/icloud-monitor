# iCloud Monitor 🌥️

A real-time dashboard for iCloud Drive sync progress on Windows — because Apple doesn't give you one.

![Dashboard screenshot](screenshot.png)

## The Problem

iCloud for Windows shows you almost nothing while syncing. Moving or copying tens of thousands of files gives you a counter like *"Uploading item 1 of 82,460"* with no ETA, no per-folder breakdown, no indication of whether it's stuck or working, and no way to see which files have errors.

This tool fixes that.

## What It Does

- **Real-time progress** — percentage complete, files uploaded vs total, animated progress bar
- **Live event log** — every file sync transition shown as it happens
- **Upload rate + ETA** — calculated from observed throughput
- **Per-state breakdown** — uploaded, cloud-only, pending, pinned, errors
- **Zero interference** — read-only, does not touch iCloud or your files

## How It Works

Uses the Windows [Cloud Filter API](https://learn.microsoft.com/en-us/windows/win32/cfapi/cloud-files-api-portal) to read sync state attributes on every file in your iCloud Drive folder, combined with `watchdog` for real-time filesystem monitoring. Serves a local Flask dashboard in your browser.

No iCloud internals are accessed. No Apple APIs are called. Everything is read from standard Windows file attributes.

## Requirements

- Windows 10 (1709+) or Windows 11
- Python 3.8+
- iCloud for Windows installed and signed in

## Installation

```bash
git clone https://github.com/YOUR_USERNAME/icloud-monitor
cd icloud-monitor
pip install -r requirements.txt
```

## Usage

1. Open `app.py` and set your iCloud Drive path (line 12):
   ```python
   ICLOUD_PATH = r"C:\Users\YOUR_USERNAME\iCloudDrive"
   ```

2. Run:
   ```bash
   python app.py
   ```

3. Browser opens automatically at `http://localhost:5050`

Press `Ctrl+C` in the terminal to stop.

## Dashboard

| Section | Description |
|---|---|
| Progress bar | Overall upload percentage with animated fill |
| Rate / ETA | Files per minute + estimated time to completion |
| Stat cards | Count per sync state |
| Live events | Real-time feed of every file state change |
| Breakdown | Visual bar chart per state |

## Sync States Explained

| State | Meaning |
|---|---|
| ✅ Uploaded & synced | File exists locally and is confirmed uploaded to iCloud |
| ☁️ Cloud only | Placeholder file — exists in iCloud but not downloaded locally |
| ⏳ Pending | Queued for upload or download |
| 📌 Pinned local | Explicitly set to always keep a local copy |
| ❌ Error | Could not read file attributes |

## Known Limitations

- Windows only (uses Windows-specific file attribute APIs)
- Rate and ETA require a few minutes of observed activity to populate
- iCloud for Windows throttles uploads independently of your connection speed — this tool monitors but cannot change that behaviour

## Roadmap

- [ ] Per-folder breakdown tree
- [ ] Desktop tray icon with progress indicator
- [ ] Stuck file detection (files not progressing)
- [ ] Error file list with paths
- [ ] Packaged `.exe` (no Python required)
- [ ] macOS support via FSEvents

## Contributing

PRs welcome. If you're hitting the iCloud Windows sync problem and want to help improve this tool, open an issue.

## License

MIT
