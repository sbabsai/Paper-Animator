---
name: paper-animator
description: >-
  Search PDF documents for occurrences of a word or phrase, preview cropped
  highlight frames as PNGs, and render fully styled MP4 videos in a single
  command using the paper-animator CLI. Use when the user wants to animate words
  or citations in PDFs, create kinetic paper highlight clips (16:9 YouTube or
  9:16 Shorts/Reels/TikTok), inspect where a term appears across PDFs, or
  customize cut timing, colors, blur, zoom, and highlight styling.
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

## Agent Workflow

### 1. Search first (`search`)

Inspect match counts, indices, pages, and context snippets before rendering:

```bash
paper-animator search paper.pdf --text "attention" --max-matches 20 --json
```

- Use `matches[i].index` and `matches[i].context` to choose only the relevant cuts (skipping headers/footnotes) via `--indices`.
- If `total_matches` is `0`, inspect whether the query is too specific (or if the PDF is a scanned image without embedded text).

### 2. Optional quick preview (`preview`)

Render 1-3 PNG frames when you want to visually verify framing, custom colors, or highlight sizing before encoding MP4:

```bash
paper-animator preview paper.pdf --text "attention" \
  -o /tmp/preview.png --indices 0 --blur radial --paper --json
```

### 3. Single-command full render (`render`)

Everything — match selection, per-cut timing, camera zoom, background/text colors, highlight color/opacity/radius, blur, texture, and audio — can be passed in a single `render` command:

```bash
paper-animator render paper.pdf --text "attention" -o out.mp4 \
  --indices 0,2-6 --wps 2.5 --hold-first 1.2 --hold-last 1.0 \
  --zoom 3.5 --bg-color cream --highlight-color "#ffeb3b" --highlight-opacity 0.45 \
  --blur radial --blur-radius 10 --radial-clear 0.25 --paper --json
```

Report the JSON fields back to the user: `output`, `frames`, `total_matches`, `rendered_indices`, `duration_seconds`, and `resolution`.

## Single-Command Flag Reference

### Cut Selection & Timing
- `--indices 0,2,4-7`: exact 0-based match indices and inclusive ranges to include in order.
- `--max-frames N`: cap rendered frames at `N`.
- `--wps FLOAT`: uniform cuts per second (`1.5` default).
- `--hold-first SEC` / `--hold-last SEC`: hold opening or closing cut longer while using `--wps` for the rest.
- `--durations 1.2,0.4,0.4,1.5`: explicit duration in seconds for every cut (or single value applied uniformly).
- `--fps INT`: MP4 encoding frame rate (`24` default).
- `--audio PATH`: `.mp3`, `.wav`, or `.aac` played on each cut transition (synced to variable durations).

### Camera & Colors
- `--orientation`: `16:9` (`landscape`) or `9:16` (`portrait`).
- `--zoom FLOAT`: framing width multiplier around matched text (`4.0` default; smaller = tighter zoom).
- `--dark` / `--no-dark`: invert page colors to dark background (blue highlight by default).
- `--bg-color COLOR`: background paper color (`cream`, `sepia`, `slate`, `#f5ebd6`, `R,G,B`). Dark backgrounds auto-invert text unless `--no-dark` or `--text-color` is set.
- `--text-color COLOR`: explicit ink/text color (`#1e293b`, `white`, `R,G,B`).

### Highlight Box
- `--highlight` / `--no-highlight`: toggle highlight box (enabled by default).
- `--highlight-size FLOAT`: box scale multiplier (`1.0` default).
- `--highlight-color COLOR`: box color (`yellow`, `blue`, `pink`, `#ffeb3b`, `#3b82f680`, `R,G,B`).
- `--highlight-opacity FLOAT`: transparency `0.0` (clear) to `1.0` (solid) (default `~0.39` light / `~0.43` dark).
- `--highlight-radius PX`: corner radius in pixels (default auto).

### Blur & Film Effects
- `--blur`: `none`, `gaussian`, `vertical`, `radial`.
- `--blur-intensity`: `low`, `medium`, `high`.
- `--blur-radius FLOAT`: exact blur radius (or vertical kernel size) overriding `--blur-intensity`.
- `--radial-clear FLOAT`: sharp center zone fraction `[0.0, 1.0)` for `radial` blur (`0.2` default).
- `--chromatic` / `--no-chromatic`, `--chromatic-offset PX` (default `6`).
- `--paper` / `--no-paper`, `--paper-intensity FLOAT` in `[0.0, 1.0]` (default `0.06`).
- `--preset PATH`: load base defaults from a GUI-saved `quickcommand.txt`.

## Visual Presets

| Style | Flags |
| --- | --- |
| Classic Paper (Default Light + Yellow) | `--blur radial --blur-intensity medium --paper --wps 2.0` |
| Warm Editorial Cream | `--bg-color cream --highlight-color orange --highlight-opacity 0.35 --blur radial --paper` |
| Vertical Shorts / Reels / TikTok | `--orientation 9:16 --zoom 3.2 --blur radial --paper --wps 2.5` |
| Dark Slate / Blue Highlight | `--bg-color slate --text-color white --highlight-color blue --chromatic --paper` |

## Error Handling & Gotchas

- **JSON errors**: With `--json`, errors print `{"ok": false, "command": "...", "error": "..."}` to stdout and exit non-zero.
- **Avoid legacy interactive mode**: Never invoke `paper-animator --cli` without `--pdf`; `search`, `preview`, and `render` are strictly non-interactive.
- **Scanned PDFs**: PyMuPDF searches embedded text layers (`page.search_for`); image-only PDFs return `0` matches unless OCR'd first.
