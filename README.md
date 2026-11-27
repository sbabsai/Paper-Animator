# Paper Animator

Convert occurrences of a searched word or phrase across PDF documents into an animated MP4 video. Each match is cropped, centered, styled with optional visual effects, and stitched into a video sequence with optional transition audio.

![Paper Animator Sample — Attention Is All You Need](examples/attention_sample.gif)

## Requirements

- Python 3.10+
- FFmpeg (bundled via `imageio-ffmpeg` with MoviePy, or installed on `PATH`)

Install as an editable package (exposes the `paper-animator` command):

```bash
pip install -e .
```

Or install dependencies directly:

```bash
pip install -r requirements.txt
```

## Usage

### Desktop GUI

```bash
paper-animator
# or: paper-animator gui
# or from source checkout: python main.py
```

1. Click **Browse PDFs** and select one or more PDF files.
2. Enter the word or phrase to highlight in **Text to Find**.
3. Configure visual effects, orientation (`16:9` or `9:16`), blur, highlight size, speed (`wps`), and optional transition audio.
4. Click **Open Live Preview** to preview matches in real time as you adjust settings.
5. Click **Export Video (MP4)** to render all selected PDFs at full resolution (`1920x1080` or `1080x1920`).
6. Optionally click **Save Quick Command** to write current settings to `quickcommand.txt` for CLI reuse.

### CLI

`paper-animator` provides composable, non-interactive subcommands (also available via `python -m paper_animator` or `python main.py`):

1. **Search PDFs** (inspect match count, pages, and context snippets before rendering):

   ```bash
   paper-animator search paper.pdf --text "attention" --json
   ```

2. **Preview PNG frames** (render 1 or more sample frames for fast inspection; light paper + yellow highlight by default):

   ```bash
   paper-animator preview paper.pdf --text "attention" -o preview.png --limit 1 --blur radial --paper --json
   ```

3. **Render MP4 video** (all selection, timing, color, opacity, zoom, and blur controls in one command):

   ```bash
   paper-animator render paper.pdf --text "attention" -o out.mp4 \
     --indices 0,2-6 --wps 2.5 --hold-first 1.2 --zoom 3.5 \
     --bg-color cream --highlight-color yellow --highlight-opacity 0.45 \
     --blur radial --blur-radius 10 --paper --json
   ```

Legacy `--cli` / `quickcommand.txt` mode remains supported:

```bash
python main.py --cli
python main.py --cli --pdf paper.pdf --text "attention" -o out.mp4 --wps 2.0 --blur Gaussian
```

Run `paper-animator --help` or `paper-animator <command> --help` for all options (`--durations`, `--hold-first`, `--hold-last`, `--indices`, `--zoom`, `--bg-color`, `--text-color`, `--highlight-color`, `--highlight-opacity`, `--highlight-radius`, `--blur-radius`, `--radial-clear`, `--chromatic-offset`, `--paper-intensity`, `--audio`, `--preset`, etc.).

## Sample Output

Generated directly via the CLI from [*Attention Is All You Need*](https://arxiv.org/pdf/1706.03762) (Vaswani et al., 2017) — looping preview above ([examples/attention_sample.gif](examples/attention_sample.gif)) and full 1080p MP4 ([examples/attention_sample.mp4](examples/attention_sample.mp4)):

```bash
paper-animator render attention_paper.pdf --text "attention" -o examples/attention_sample.mp4 \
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
- **CLI presets**: stored in `quickcommand.txt` in the working directory (loaded automatically by `--cli`, or explicitly via `--preset`).

## Project Structure

```text
Paper-Animator/
├── pyproject.toml                   # Package metadata, dependencies, and `paper-animator` entrypoint
├── requirements.txt                 # Direct runtime dependencies
├── main.py                          # Thin root launcher for source checkouts
├── src/
│   └── paper_animator/
│       ├── __init__.py
│       ├── __main__.py              # `python -m paper_animator` entrypoint
│       ├── cli/
│       │   ├── app.py               # Subcommand & legacy CLI argument parser
│       │   └── commands.py          # Search, preview, render, skill, and legacy CLI handlers
│       ├── config/
│       │   ├── manager.py           # Persistent GUI preferences (`~/.paper_animator/config.json`)
│       │   └── quick_command.py     # `quickcommand.txt` preset loader/saver
│       ├── core/
│       │   ├── effects.py           # Highlight, blur, chromatic aberration, paper grain
│       │   ├── pdf_processor.py     # PDF search, context extraction, centered frame rendering
│       │   └── video_renderer.py    # H.264 MP4 encoding and transition audio via MoviePy
│       └── gui/
│           └── controller.py        # CustomTkinter GUI and live preview controller
├── skills/
│   └── paper-animator/
│       └── SKILL.md                 # Open Agent Skills definition
├── examples/
│   ├── attention_sample.gif       # Looping README preview GIF
│   └── attention_sample.mp4       # Sample 1080p MP4 from arXiv:1706.03762
└── tests/                           # Pytest unit and end-to-end CLI tests
```

## Tests

```bash
pip install -e ".[dev]"
pytest -v
```

## License

MIT License — see [LICENSE](LICENSE).
