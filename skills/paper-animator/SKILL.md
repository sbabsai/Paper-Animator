---
name: paper-animator
description: >-
  Search PDF documents for occurrences of a word or phrase, preview cropped
  highlight frames as PNGs, and render animated MP4 videos using the
  paper-animator CLI. Use when the user wants to animate words or citations in
  PDFs, create kinetic paper highlight clips (16:9 YouTube or 9:16
  Shorts/Reels/TikTok), inspect where a term appears across PDFs, or preview
  stylized document frames before exporting video.
license: MIT
compatibility: >-
  Requires Python 3.10+, the paper-animator package (PyMuPDF, Pillow, NumPy,
  MoviePy), and FFmpeg (bundled via imageio-ffmpeg or installed on PATH).
metadata:
  author: sbabsai
  version: "2.1.0"
  repository: https://github.com/sbabsai/Paper-Animator
---

# Paper Animator

Operate `paper-animator` headlessly via its CLI (`paper-animator`, `python -m paper_animator`, or `python main.py` from the repository root). Always pass `--json` on `search`, `preview`, and `render` so stdout returns structured JSON and logs stay on stderr.

## Preflight

Verify the CLI is available before running jobs:

```bash
paper-animator --version
```

If `paper-animator` is not on `PATH`, run from the repository checkout using `python main.py ...` or `python -m paper_animator ...`, or install it with `pip install -e .`.

## Recommended Agent Workflow

Follow this three-step sequence so you never waste time encoding broken or oversized videos:

### 1. Search first (`search`)

Check match counts, page distribution, and context snippets before rendering any video:

```bash
paper-animator search paper.pdf --text "attention" --max-matches 20 --json
```

- Inspect `total_matches` in the JSON output.
- If `total_matches` is `0`, inspect whether the query is too specific (or if the PDF is a scanned image without embedded text) and suggest/try an alternative query.
- If `total_matches` is very large (e.g. > 100), pass `--max-frames` to `render` or increase `--wps` so the output clip stays concise.

### 2. Preview sample frame(s) (`preview`)

Render 1-3 fast PNG frames to verify highlight sizing, framing, and blur before encoding MP4 (uses the light paper background with yellow highlight by default):

```bash
paper-animator preview paper.pdf --text "attention" \
  -o /tmp/preview.png --limit 1 \
  --orientation 16:9 --blur radial --blur-intensity medium \
  --paper --json
```

- Read the resulting PNG path(s) in `files` if visual inspection is available.
- Adjust `--highlight-size` (default `1.0`, typical range `1.0`–`3.0`), `--orientation`, or blur flags if the highlight box looks tight or the aspect ratio doesn't match the target platform.
- Omit `.png` and pass a directory (e.g. `-o /tmp/previews --indices 0,5`) when inspecting multiple specific matches.

### 3. Render final MP4 (`render`)

```bash
paper-animator render paper.pdf --text "attention" -o out.mp4 \
  --orientation 16:9 --blur radial --blur-intensity medium \
  --paper --wps 2.0 --json
```

Multiple PDFs can be passed in sequence (`paper-animator render a.pdf b.pdf --text "attention" -o out.mp4 --json`).

Report the JSON fields back to the user: `output`, `frames`, `total_matches`, `duration_seconds`, and `resolution`.

## Visual & Speed Presets

| Use Case | Recommended Flags |
| --- | --- |
| Classic Paper Highlight (Default Light + Yellow) | `--orientation 16:9 --blur radial --blur-intensity medium --paper --wps 2.0` |
| Vertical Shorts / Reels / TikTok | `--orientation 9:16 --blur radial --blur-intensity medium --paper --wps 2.5` |
| Rapid Keyword Montage | `--wps 8.0 --max-frames 60` |
| Optional Dark Invert (Blue Highlight) | `--dark --chromatic` |
| Plain Crop (no highlight box) | `--no-highlight` |

### Reference Flags

- `--orientation`: `16:9` (`landscape`) or `9:16` (`portrait`).
- `--dark` / `--no-dark`: invert page colors to dark theme (blue highlight instead of yellow).
- `--highlight` / `--no-highlight`: toggle centered highlighter box.
- `--highlight-size`: float multiplier around matched word (`1.0` default).
- `--blur`: `none`, `gaussian`, `vertical`, `radial` (alias for `Radial (Center Clear)`).
- `--blur-intensity`: `low`, `medium`, `high`.
- `--chromatic` / `--no-chromatic`: RGB channel shift.
- `--paper` / `--no-paper`: subtle grain overlay.
- `--wps`: matches per second (`1.5` default). Higher = faster cuts.
- `--fps`: MP4 encoding frame rate (`24` default).
- `--audio`: path to `.mp3`, `.wav`, or `.aac` played on every frame transition.
- `--max-frames`: cap number of rendered frames.
- `--preset`: path to a `quickcommand.txt` preset file saved by the GUI.

## Error Handling & Gotchas

- **JSON errors**: With `--json`, errors print `{"ok": false, "command": "...", "error": "..."}` to stdout and exit non-zero.
- **Avoid legacy interactive mode**: Never invoke `paper-animator --cli` without `--pdf`; `search`, `preview`, and `render` are strictly non-interactive and safe for agents.
- **Scanned PDFs**: PyMuPDF searches embedded text layers (`page.search_for`); image-only PDFs return `0` matches unless OCR'd first.
- **Encrypted PDFs**: Reported with an `"Encrypted PDF"` error in `search`.
