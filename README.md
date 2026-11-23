# Paper Animator

Convert occurrences of a searched word or phrase across PDF documents into an animated MP4 video. Each match is cropped, centered, styled with optional visual effects, and stitched into a video sequence with optional transition audio.

## Requirements

- Python 3.10+
- FFmpeg (bundled via `imageio-ffmpeg` with MoviePy, or installed on `PATH`)

Install dependencies:

```bash
pip install -r requirements.txt
```

## Usage

### GUI

```bash
python main.py
```

1. Click **Browse PDFs** and select one or more PDF files.
2. Enter the word or phrase to highlight in **Text to Find**.
3. Configure visual effects, orientation (`16:9` or `9:16`), blur, highlight size, speed (`wps`), and optional transition audio.
4. Click **Open Live Preview** to preview matches in real time as you adjust settings.
5. Click **Export Video (MP4)** to render all selected PDFs at full resolution (`1920x1080` or `1080x1920`).
6. Optionally click **Save Quick Command** to write current settings to `quickcommand.txt` for CLI reuse.

### CLI

Interactive mode (uses defaults from `quickcommand.txt` if present):

```bash
python main.py --cli
```

Non-interactive batch mode:

```bash
python main.py --cli --pdf paper.pdf --text "attention" -o out.mp4 --wps 2.0 --dark --blur Gaussian
```

Run `python main.py --help` to see all CLI options (`--debug`, `--orientation`, `--chromatic`, `--paper`, `--highlight-size`, `--audio`, etc.).

## Configuration

- **GUI preferences**: stored in `~/.paper_animator/config.json`.
- **CLI presets**: stored in `quickcommand.txt` in the working directory.

## Project Structure

```text
Paper-Animator/
├── main.py               # Entry point and CLI argument parser
├── gui_controller.py     # CustomTkinter GUI and live preview controller
├── cli_mode.py           # CLI runner and quickcommand.txt config
├── pdf_processor.py      # PDF search and centered frame rendering
├── effects_processor.py  # Highlight, blur, chromatic aberration, paper grain
├── video_renderer.py     # MP4 video and audio encoding via MoviePy
├── config_manager.py     # Persistent user preferences
└── requirements.txt      # Python dependencies
```

## License

MIT License — see [LICENSE](LICENSE).
