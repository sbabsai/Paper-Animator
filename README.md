# Paper Animator

Convert occurrences of a searched word, phrase, or regex across PDF documents and arXiv papers into animated **MP4**, **GIF**, or **WebM** videos. Each match is cropped, centered, styled with accessible visual presets and optional effects, and stitched into a video sequence with optional transitions, captions (`.srt`/`.vtt`), and transition audio.

![Paper Animator Sample — Attention Is All You Need](examples/attention_sample.gif)

## Requirements & Installation

- Python 3.10+
- FFmpeg (bundled via `imageio-ffmpeg` with MoviePy, or installed on `PATH`)

Core CLI & rendering install (headless-friendly, no Tk required):

```bash
pip install -e .
```

Install optional extras for the **Desktop GUI**, **Browser Web App**, or both:

```bash
pip install -e ".[gui]"   # CustomTkinter desktop application
pip install -e ".[web]"   # FastAPI browser-based web studio
pip install -e ".[all]"   # Desktop GUI + Browser Web App
```

Or install all dependencies directly:

```bash
pip install -r requirements.txt
```

## Usage

### Browser Web App

Launch the accessible browser-based studio with drag-and-drop PDF upload, direct arXiv/URL fetching, interactive match curation, live WCAG contrast & photosensitive rate indicators, live frame player (`Space`, `←`/`→`), and MP4/GIF/WebM/subtitle export:

```bash
paper-animator web
# Custom host/port: paper-animator web --host 0.0.0.0 --port 8000 --no-open
```

### Desktop GUI

```bash
paper-animator
# or: paper-animator gui
# or from source checkout: python main.py
```

- Supports **System / Light / Dark** appearance modes, **UI scaling** (`85%`–`130%`), and keyboard shortcuts (`Ctrl+O` open PDFs, `Ctrl+P` live preview, `Ctrl+E` export, `Ctrl+M` curate matches, `Space` play/pause, `←`/`→` step frames).
- Load local PDFs or paste an **arXiv ID / PDF URL**, reorder/remove files, curate individual matches, pick accessible style presets, and export **MP4**, **GIF**, or **WebM** with optional `.srt`/`.vtt` captions.

### CLI

`paper-animator` provides composable, non-interactive subcommands (also available via `python -m paper_animator` or `python main.py`). Any subcommand accepts local `.pdf` paths, direct `http(s)://` PDF URLs, or arXiv IDs/URLs (e.g. `1706.03762` or `https://arxiv.org/abs/1706.03762`, cached locally in `~/.paper_animator/cache/pdfs`):

1. **Search PDFs** (supports `--whole-word`, `--case-sensitive`, `--regex`, and scanned-PDF detection):

   ```bash
   paper-animator search 1706.03762 --text "attention" --whole-word --json
   ```

2. **Preview PNG frames** (with accessible `--style-preset` and WCAG contrast reporting):

   ```bash
   paper-animator preview paper.pdf --text "attention" -o preview.png --limit 1 \
     --style-preset paper --citation --json
   ```

3. **Render MP4, GIF, or WebM** (with transitions, captions, timing, color, opacity, zoom, and blur controls):

   ```bash
   paper-animator render paper.pdf --text "attention" -o out.mp4 \
     --indices 0,2-6 --wps 2.5 --hold-first 1.2 --zoom 3.5 \
     --style-preset colorblind-safe --transition crossfade \
     --citation --subtitles srt --json
   ```

   Export an animated GIF or WebM directly by extension or `--format`:

   ```bash
   paper-animator render paper.pdf --text "attention" -o out.gif --max-frames 12 --transition ken-burns
   ```

Legacy `--cli` / `quickcommand.txt` mode remains supported:

```bash
python main.py --cli
python main.py --cli --pdf paper.pdf --text "attention" -o out.mp4 --wps 2.0 --blur Gaussian
```

Run `paper-animator --help` or `paper-animator <command> --help` for all options.

## Accessibility Features

- **Accessible Style Presets (`--style-preset`)**: `paper`, `high-contrast-light`, `high-contrast-dark`, `colorblind-safe` (Okabe-Ito), `sepia-focus`, and `midnight`.
- **WCAG 2.1 Contrast Reporting**: Live contrast ratio (`AA` / `AAA`) validation in CLI JSON output, Web App, and Desktop GUI.
- **Photosensitive / Flash-Rate Guardrails**: Automatic warning when cut speed exceeds `3.0` cuts/second (WCAG 2.3.1 guideline), paired with softer `--transition crossfade` support.
- **Captions & Citation Overlays**: Export synced `.srt` or `.vtt` subtitle transcripts (`--subtitles srt|vtt`) and optional page/document citation badges (`--citation`).
- **Inclusive UI**: System/Light/Dark/High-Contrast themes, UI font scaling, ARIA landmarks, and keyboard navigation across both Web and Desktop interfaces.

## Sample Output

Generated directly via the CLI from [*Attention Is All You Need*](https://arxiv.org/pdf/1706.03762) (Vaswani et al., 2017) — looping preview above ([examples/attention_sample.gif](examples/attention_sample.gif)) and full 1080p MP4 ([examples/attention_sample.mp4](examples/attention_sample.mp4)):

```bash
paper-animator render 1706.03762 --text "attention" -o examples/attention_sample.mp4 \
  --max-frames 15 --wps 2.5 --blur radial --blur-intensity medium --paper --json
```

## AI Agent Integration (CLI + Skill)

Paper Animator is built for AI agents using a **CLI + Agent Skill** architecture:

- **Agent-friendly CLI**: `search`, `preview`, and `render` are strictly non-interactive, write logs to `stderr`, and emit structured `--json` responses to `stdout`.
- **Agent Skill (`skills/paper-animator/SKILL.md`)**: Teaches Skill-compatible agents (Antigravity, Claude Code, Codex, Cursor, OpenCode) the `search` → `preview` → `render` workflow and visual presets.

Install the skill into any project or global agent directory:

```bash
# Using skills.sh
npx skills add sbabsai/Paper-Animator

# Or using the built-in CLI installer
paper-animator skill install                  # installs to ./.agents/skills/paper-animator/SKILL.md
paper-animator skill install --agent claude   # installs to ./.claude/skills/paper-animator/SKILL.md
paper-animator skill install --global         # installs to ~/.agents/skills/paper-animator/SKILL.md
```

## Configuration

- **GUI preferences**: stored in `~/.paper_animator/config.json`.
- **Downloaded URL/arXiv PDF cache**: stored in `~/.paper_animator/cache/pdfs/`.
- **CLI presets**: stored in `quickcommand.txt` in the working directory (loaded automatically by `--cli`, or explicitly via `--preset`).

## Project Structure

```text
Paper-Animator/
├── pyproject.toml                   # Package metadata, optional [gui]/[web] extras, `paper-animator` entrypoint
├── requirements.txt                 # Direct runtime dependencies
├── main.py                          # Thin root launcher for source checkouts
├── .github/workflows/
│   ├── ci.yml                       # Pytest matrix (Python 3.10–3.12) & wheel/sdist build checks
│   └── publish.yml                  # Automated PyPI release publishing (Trusted Publishing)
├── src/
│   └── paper_animator/
│       ├── __init__.py
│       ├── __main__.py              # `python -m paper_animator` entrypoint
│       ├── cli/
│       │   ├── app.py               # Subcommand (`search`, `preview`, `render`, `gui`, `web`, `skill`) & legacy parser
│       │   └── commands.py          # Search, preview, render, skill, and legacy CLI handlers
│       ├── config/
│       │   ├── manager.py           # Persistent GUI preferences (`~/.paper_animator/config.json`)
│       │   └── quick_command.py     # `quickcommand.txt` preset loader/saver
│       ├── core/
│       │   ├── effects.py           # Highlight, cached radial blur, contrast checks, accessible presets, citation badge
│       │   ├── pdf_processor.py     # Whole-word/case/regex PDF search, scanned-PDF detection, streaming frames
│       │   ├── sources.py           # Direct PDF URL & arXiv ID/URL resolver with disk caching
│       │   ├── subtitles.py         # SRT/VTT caption export & photosensitive flash-rate guardrails
│       │   └── video_renderer.py    # Memory-efficient MP4/WebM/GIF rendering with cut/crossfade/ken-burns transitions
│       ├── gui/
│       │   └── controller.py        # CustomTkinter desktop GUI with themes, scaling, shortcuts, match curation
│       └── web/
│           ├── server.py            # FastAPI backend for browser-based Paper Animator web app
│           └── static/index.html    # Accessible, responsive HTML/CSS/JS frontend
├── skills/
│   └── paper-animator/
│       └── SKILL.md                 # Open Agent Skills definition
├── examples/
│   ├── attention_sample.gif       # Looping README preview GIF
│   └── attention_sample.mp4       # Sample 1080p MP4 from arXiv:1706.03762
└── tests/                           # Pytest unit, CLI, and Web API tests
```

## Tests

```bash
pip install -e ".[dev]"
pytest -v
```

## License

MIT License — see [LICENSE](LICENSE).
