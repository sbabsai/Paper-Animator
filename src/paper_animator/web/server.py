"""FastAPI backend for the Paper Animator browser-based web app."""

from __future__ import annotations

import base64
import io
import os
import re
import shutil
import tempfile
import threading
import uuid
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from paper_animator import __version__
from paper_animator.cli.commands import build_render_settings, serialize_settings
from paper_animator.core import (
    ACCESSIBLE_PRESETS,
    NAMED_COLORS,
    PDFProcessor,
    VideoRenderer,
    check_photosensitive_warning,
    download_pdf_url,
    evaluate_contrast,
    normalize_output_format,
    normalize_transition,
    write_subtitles,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class SessionFile(BaseModel):
    id: str
    name: str
    path: str
    source: str = "upload"


class SessionState:
    """Tracks uploaded/fetched PDFs, optional audio, and rendered outputs for a session."""

    def __init__(self, session_id: str, work_dir: Path):
        self.session_id = session_id
        self.work_dir = work_dir
        self.files: List[SessionFile] = []
        self.audio_path: Optional[str] = None
        self.audio_name: Optional[str] = None
        self.outputs: Dict[str, Path] = {}


class FetchUrlRequest(BaseModel):
    session_id: Optional[str] = None
    url: str


class ReorderFilesRequest(BaseModel):
    file_ids: List[str]


class SearchRequest(BaseModel):
    session_id: str
    text: str
    whole_word: bool = False
    case_sensitive: bool = False
    regex: bool = False
    max_matches: int = 200
    context_chars: int = 120


class VisualSettingsPayload(BaseModel):
    style_preset: Optional[str] = None
    dark_theme: Optional[bool] = None
    bg_color: Optional[str] = None
    text_color: Optional[str] = None
    highlight: Optional[bool] = None
    highlight_color: Optional[str] = None
    highlight_opacity: Optional[float] = None
    highlight_radius: Optional[int] = None
    chromatic: Optional[bool] = None
    chromatic_offset: Optional[int] = None
    paper: Optional[bool] = None
    paper_intensity: Optional[float] = None
    orientation: Optional[str] = "16:9"
    blur_type: Optional[str] = "None"
    blur_intensity: Optional[str] = "Low"
    blur_radius: Optional[float] = None
    radial_clear: Optional[float] = None
    size_multiplier: Optional[float] = 1.0
    zoom: Optional[float] = 4.0
    show_citation: Optional[bool] = False


class PreviewRequest(VisualSettingsPayload):
    session_id: str
    text: str
    whole_word: bool = False
    case_sensitive: bool = False
    regex: bool = False
    indices: Optional[List[int]] = None
    limit: int = Field(default=12, ge=1, le=50)
    wps: float = Field(default=1.5, gt=0.0, le=50.0)


class RenderRequest(VisualSettingsPayload):
    session_id: str
    text: str
    whole_word: bool = False
    case_sensitive: bool = False
    regex: bool = False
    indices: Optional[List[int]] = None
    max_frames: Optional[int] = Field(default=None, ge=1)
    wps: float = Field(default=1.5, gt=0.0, le=50.0)
    fps: int = Field(default=24, ge=1, le=60)
    hold_first: Optional[float] = None
    hold_last: Optional[float] = None
    output_format: str = "mp4"
    transition: str = "cut"
    transition_duration: float = 0.15
    subtitles: Optional[str] = None  # "srt" | "vtt" | None


def _safe_filename(name: str, default_ext: str = ".pdf") -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name).strip("._")
    if not clean:
        clean = f"document{default_ext}"
    if default_ext and not clean.lower().endswith(default_ext):
        clean += default_ext
    return clean


def create_app(base_temp_dir: Optional[Path] = None) -> FastAPI:
    """Create and configure the Paper Animator FastAPI application."""
    app = FastAPI(
        title="Paper Animator Web",
        version=__version__,
        description="Accessible browser-based UI for animating searched text across PDFs and arXiv papers.",
    )

    root_tmp = Path(base_temp_dir) if base_temp_dir else Path(tempfile.mkdtemp(prefix="paper_animator_web_"))
    root_tmp.mkdir(parents=True, exist_ok=True)
    sessions: Dict[str, SessionState] = {}
    lock = threading.Lock()

    def get_or_create_session(session_id: Optional[str] = None) -> SessionState:
        with lock:
            if session_id and session_id in sessions:
                return sessions[session_id]
            sid = session_id if (session_id and re.fullmatch(r"[A-Za-z0-9_-]{4,64}", session_id)) else uuid.uuid4().hex[:16]
            sdir = root_tmp / sid
            sdir.mkdir(parents=True, exist_ok=True)
            state = SessionState(sid, sdir)
            sessions[sid] = state
            return state

    def require_session(session_id: str) -> SessionState:
        with lock:
            state = sessions.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Session not found. Please upload or fetch a PDF first.")
        return state

    def _serialize_session(state: SessionState) -> Dict[str, Any]:
        return {
            "session_id": state.session_id,
            "files": [
                {"id": f.id, "name": f.name, "source": f.source}
                for f in state.files
            ],
            "audio": state.audio_name,
        }

    def _build_settings_from_payload(payload: VisualSettingsPayload, *, preview_mode: bool) -> Dict[str, Any]:
        try:
            return build_render_settings(
                style_preset=payload.style_preset or None,
                dark_theme=payload.dark_theme,
                bg_color=payload.bg_color or None,
                text_color=payload.text_color or None,
                highlight=payload.highlight,
                highlight_color=payload.highlight_color or None,
                highlight_opacity=payload.highlight_opacity,
                highlight_radius=payload.highlight_radius,
                chromatic=payload.chromatic,
                chromatic_offset=payload.chromatic_offset,
                paper=payload.paper,
                paper_intensity=payload.paper_intensity,
                orientation=payload.orientation,
                blur_type=payload.blur_type,
                blur_intensity=payload.blur_intensity,
                blur_radius=payload.blur_radius,
                radial_clear=payload.radial_clear,
                size_multiplier=payload.size_multiplier,
                zoom=payload.zoom,
                show_citation=payload.show_citation,
                preview_mode=preview_mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        index_file = STATIC_DIR / "index.html"
        if not index_file.is_file():
            raise HTTPException(status_code=500, detail="Web UI assets not found.")
        return HTMLResponse(index_file.read_text(encoding="utf-8"))

    @app.get("/api/health")
    async def health() -> Dict[str, Any]:
        return {"ok": True, "version": __version__}

    @app.get("/api/presets")
    async def presets() -> Dict[str, Any]:
        return {
            "presets": ACCESSIBLE_PRESETS,
            "named_colors": list(NAMED_COLORS.keys()),
        }

    @app.post("/api/upload")
    async def upload_pdfs(
        files: List[UploadFile] = File(...),
        session_id: Optional[str] = Form(default=None),
    ) -> Dict[str, Any]:
        state = get_or_create_session(session_id)
        for upload in files:
            filename = upload.filename or "document.pdf"
            if not filename.lower().endswith(".pdf"):
                raise HTTPException(status_code=400, detail=f"Only .pdf files are supported (got '{filename}').")
            file_id = uuid.uuid4().hex[:10]
            dest = state.work_dir / f"{file_id}_{_safe_filename(filename)}"
            content = await upload.read()
            if not content.lstrip()[:5].startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail=f"'{filename}' is not a valid PDF document.")
            dest.write_bytes(content)
            state.files.append(SessionFile(id=file_id, name=Path(filename).name, path=str(dest), source="upload"))
        return _serialize_session(state)

    @app.post("/api/upload-audio")
    async def upload_audio(
        file: UploadFile = File(...),
        session_id: Optional[str] = Form(default=None),
    ) -> Dict[str, Any]:
        state = get_or_create_session(session_id)
        filename = file.filename or "audio.wav"
        ext = Path(filename).suffix.lower()
        if ext not in (".mp3", ".wav", ".aac", ".ogg", ".m4a"):
            raise HTTPException(status_code=400, detail="Audio must be .mp3, .wav, .aac, .ogg, or .m4a.")
        dest = state.work_dir / f"audio_{uuid.uuid4().hex[:8]}{ext}"
        dest.write_bytes(await file.read())
        state.audio_path = str(dest)
        state.audio_name = Path(filename).name
        return _serialize_session(state)

    @app.delete("/api/audio/{session_id}")
    async def clear_audio(session_id: str) -> Dict[str, Any]:
        state = require_session(session_id)
        state.audio_path = None
        state.audio_name = None
        return _serialize_session(state)

    @app.post("/api/fetch-url")
    async def fetch_url(req: FetchUrlRequest) -> Dict[str, Any]:
        state = get_or_create_session(req.session_id)
        try:
            cached_path = download_pdf_url(req.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        file_id = uuid.uuid4().hex[:10]
        display_name = req.url.strip()
        dest = state.work_dir / f"{file_id}_{cached_path.name}"
        shutil.copy2(cached_path, dest)
        state.files.append(SessionFile(id=file_id, name=display_name, path=str(dest), source="url"))
        return _serialize_session(state)

    @app.delete("/api/files/{session_id}/{file_id}")
    async def delete_file(session_id: str, file_id: str) -> Dict[str, Any]:
        state = require_session(session_id)
        kept = []
        for f in state.files:
            if f.id == file_id:
                try:
                    os.remove(f.path)
                except OSError:
                    pass
            else:
                kept.append(f)
        state.files = kept
        return _serialize_session(state)

    @app.post("/api/files/{session_id}/reorder")
    async def reorder_files(session_id: str, req: ReorderFilesRequest) -> Dict[str, Any]:
        state = require_session(session_id)
        by_id = {f.id: f for f in state.files}
        reordered = [by_id[fid] for fid in req.file_ids if fid in by_id]
        for f in state.files:
            if f.id not in req.file_ids:
                reordered.append(f)
        state.files = reordered
        return _serialize_session(state)

    @app.post("/api/search")
    async def search_endpoint(req: SearchRequest) -> Dict[str, Any]:
        state = require_session(req.session_id)
        if not state.files:
            raise HTTPException(status_code=400, detail="Please upload or fetch at least one PDF first.")
        if not req.text.strip():
            raise HTTPException(status_code=400, detail="Search text is required.")

        processor = PDFProcessor()
        try:
            result = processor.search_pdfs(
                [f.path for f in state.files],
                req.text,
                max_matches=req.max_matches,
                context_chars=req.context_chars,
                whole_word=req.whole_word,
                case_sensitive=req.case_sensitive,
                regex=req.regex,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {"ok": True, **result.to_dict()}

    @app.post("/api/preview")
    async def preview_endpoint(req: PreviewRequest) -> Dict[str, Any]:
        state = require_session(req.session_id)
        if not state.files:
            raise HTTPException(status_code=400, detail="Please upload or fetch at least one PDF first.")
        if not req.text.strip():
            raise HTTPException(status_code=400, detail="Search text is required.")

        settings = _build_settings_from_payload(req, preview_mode=True)
        processor = PDFProcessor()
        try:
            summary = processor.search_pdfs(
                [f.path for f in state.files],
                req.text,
                max_matches=0,
                context_chars=0,
                whole_word=req.whole_word,
                case_sensitive=req.case_sensitive,
                regex=req.regex,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if summary.total_matches == 0:
            raise HTTPException(status_code=404, detail=f"No matches found for '{req.text}'.")

        if req.indices is not None:
            selected = [i for i in req.indices if 0 <= i < summary.total_matches][: req.limit]
        else:
            selected = list(range(min(req.limit, summary.total_matches)))

        if not selected:
            raise HTTPException(status_code=400, detail="No valid match indices selected.")

        encoded_frames = []
        for rec, img in processor.iter_frames(
            [f.path for f in state.files],
            req.text,
            settings,
            frame_indices=selected,
            whole_word=req.whole_word,
            case_sensitive=req.case_sensitive,
            regex=req.regex,
            context_chars=120,
        ):
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            encoded_frames.append(
                {
                    "index": rec.index,
                    "file": rec.file,
                    "page": rec.page,
                    "context": rec.context,
                    "data_url": f"data:image/png;base64,{b64}",
                }
            )

        contrast = evaluate_contrast(settings)
        warnings: List[str] = []
        photo_warn = check_photosensitive_warning(req.wps)
        if photo_warn:
            warnings.append(photo_warn)
        if contrast.get("warning"):
            warnings.append(str(contrast["warning"]))

        return {
            "ok": True,
            "total_matches": summary.total_matches,
            "frames": encoded_frames,
            "contrast": contrast,
            "warnings": warnings,
            "settings": serialize_settings(settings),
        }

    @app.post("/api/render")
    async def render_endpoint(req: RenderRequest) -> Dict[str, Any]:
        state = require_session(req.session_id)
        if not state.files:
            raise HTTPException(status_code=400, detail="Please upload or fetch at least one PDF first.")
        if not req.text.strip():
            raise HTTPException(status_code=400, detail="Search text is required.")

        settings = _build_settings_from_payload(req, preview_mode=False)
        try:
            fmt = normalize_output_format(req.output_format, f"output.{req.output_format}")
            transition = normalize_transition(req.transition)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        processor = PDFProcessor()
        try:
            summary = processor.search_pdfs(
                [f.path for f in state.files],
                req.text,
                max_matches=0,
                context_chars=0,
                whole_word=req.whole_word,
                case_sensitive=req.case_sensitive,
                regex=req.regex,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if summary.total_matches == 0:
            raise HTTPException(status_code=404, detail=f"No matches found for '{req.text}'.")

        selected: Optional[List[int]] = None
        if req.indices is not None:
            selected = [i for i in req.indices if 0 <= i < summary.total_matches]
            if req.max_frames is not None:
                selected = selected[: req.max_frames]
            if not selected:
                raise HTTPException(status_code=400, detail="No valid match indices selected.")

        records = []
        frames = []
        for rec, img in processor.iter_frames(
            [f.path for f in state.files],
            req.text,
            settings,
            max_frames=req.max_frames,
            frame_indices=selected,
            whole_word=req.whole_word,
            case_sensitive=req.case_sensitive,
            regex=req.regex,
            context_chars=120 if req.subtitles else 0,
        ):
            records.append(rec)
            frames.append(img)

        if not frames:
            raise HTTPException(status_code=400, detail="No frames were generated.")

        frame_durations = [1.0 / req.wps] * len(frames)
        if req.hold_first is not None and req.hold_first > 0:
            frame_durations[0] = float(req.hold_first)
        if req.hold_last is not None and req.hold_last > 0:
            frame_durations[-1] = float(req.hold_last)

        job_id = uuid.uuid4().hex[:8]
        out_name = f"paper_animator_{job_id}.{fmt}"
        out_path = state.work_dir / out_name

        renderer = VideoRenderer()
        ok = renderer.save_video(
            frames,
            str(out_path),
            audio_path=state.audio_path,
            wps=req.wps,
            fps=req.fps,
            durations=frame_durations,
            output_format=fmt,
            transition=transition,
            transition_duration=req.transition_duration,
        )
        if not ok:
            raise HTTPException(status_code=500, detail="Rendering failed.")

        state.outputs[out_name] = out_path

        subtitles_url: Optional[str] = None
        if req.subtitles and req.subtitles.lower() in ("srt", "vtt"):
            sub_fmt = req.subtitles.lower()
            sub_name = f"paper_animator_{job_id}.{sub_fmt}"
            sub_path = write_subtitles(state.work_dir / sub_name, records, frame_durations, fmt=sub_fmt)
            state.outputs[sub_name] = sub_path
            subtitles_url = f"/api/download/{state.session_id}/{sub_name}"

        contrast = evaluate_contrast(settings)
        warnings: List[str] = []
        photo_warn = check_photosensitive_warning(req.wps, frame_durations)
        if photo_warn:
            warnings.append(photo_warn)
        if contrast.get("warning"):
            warnings.append(str(contrast["warning"]))

        return {
            "ok": True,
            "download_url": f"/api/download/{state.session_id}/{out_name}",
            "filename": out_name,
            "format": fmt,
            "transition": transition,
            "subtitles_url": subtitles_url,
            "frames": len(frames),
            "duration_seconds": round(sum(frame_durations), 3),
            "contrast": contrast,
            "warnings": warnings,
        }

    @app.get("/api/download/{session_id}/{filename}")
    async def download_output(session_id: str, filename: str) -> FileResponse:
        state = require_session(session_id)
        path = state.outputs.get(filename)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Output file not found.")
        return FileResponse(path=str(path), filename=filename)

    return app


def launch_web(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> int:
    """Launch the Uvicorn server hosting the Paper Animator web application."""
    import uvicorn

    app = create_app()
    url = f"http://{host}:{port}"
    print(f"Paper Animator Web running at {url}")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0
