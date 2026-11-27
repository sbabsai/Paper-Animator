import hashlib
import logging
import os
import sys
import threading
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image

from paper_animator.config import ConfigManager, QuickCommandConfig
from paper_animator.core import PDFProcessor, VideoRenderer

logger = logging.getLogger(__name__)


class GUIController:
    """Main GUI controller for Paper Animator."""

    PREVIEW_DEBOUNCE_MS = 400
    MAX_PREVIEW_CACHE = 3

    def __init__(self, root: ctk.CTk):
        self.root = root
        self.root.title("Paper Animator")

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.config_manager = ConfigManager()
        self.pdf_processor = PDFProcessor()
        self.video_renderer = VideoRenderer()

        self.pdf_files: List[str] = []
        self.preview_frames: List[Image.Image] = []
        self._preview_tk_frames: List[ctk.CTkImage] = []
        self._last_preview_size: Optional[Tuple[int, int]] = None

        self.preview_window: Optional[ctk.CTkToplevel] = None
        self.preview_canvas_label: Optional[ctk.CTkLabel] = None
        self.preview_running = False
        self.current_frame_idx = 0

        self._preview_debounce_id: Optional[str] = None
        self._playback_after_id: Optional[str] = None
        self._preview_cancel_event: Optional[threading.Event] = None
        self._preview_job_id = 0
        self._preview_cache: Dict[str, List[Image.Image]] = {}
        self._last_settings_hash: Optional[str] = None
        self._is_closing = False

        self._configure_window()
        self._build_ui()
        self._load_saved_settings()

    def _configure_window(self) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        width = max(560, min(int(screen_w * 0.55), 760))
        height = max(560, min(int(screen_h * 0.80), 860))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)

        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(520, 520)
        self.root.configure(fg_color="#0d0d0f")
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

    def _make_section(self, row: int, pady: Tuple[int, int] = (0, 10)) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(
            self.scroll_frame,
            fg_color="#17171b",
            border_color="#2c2c34",
            border_width=1,
            corner_radius=12,
        )
        frame.grid(row=row, column=0, padx=8, pady=pady, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)
        return frame

    def _build_ui(self) -> None:
        self.scroll_frame = ctk.CTkScrollableFrame(
            self.root,
            fg_color="transparent",
            scrollbar_button_color="#3b82f6",
            scrollbar_button_hover_color="#2563eb",
        )
        self.scroll_frame.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)
        self.scroll_frame.grid_columnconfigure(0, weight=1)

        self._build_header(row=0)
        self._build_file_section(row=1)
        self._build_text_section(row=2)
        self._build_visual_section(row=3)
        self._build_speed_section(row=4)
        self._build_audio_section(row=5)
        self._build_actions_section(row=6)
        self._build_status_bar(row=7)

    def _build_header(self, row: int) -> None:
        header = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        header.grid(row=row, column=0, padx=8, pady=(4, 14), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Paper Animator",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color="#ffffff",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text="Highlight searched text across PDFs and export as MP4",
            font=ctk.CTkFont(size=13),
            text_color="#9ca3af",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    def _build_file_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            section,
            text="PDF Documents",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 8), sticky="w")

        self.btn_files = ctk.CTkButton(
            section,
            text="Browse PDFs",
            command=self.select_pdfs,
            fg_color="#3b82f6",
            hover_color="#2563eb",
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.btn_files.grid(row=1, column=0, padx=(16, 12), pady=(0, 14), sticky="w")

        self.lbl_file_count = ctk.CTkLabel(
            section,
            text="No files selected",
            font=ctk.CTkFont(size=13),
            text_color="#9ca3af",
            anchor="w",
        )
        self.lbl_file_count.grid(row=1, column=1, padx=(0, 16), pady=(0, 14), sticky="ew")

    def _build_text_section(self, row: int) -> None:
        section = self._make_section(row)

        ctk.CTkLabel(
            section,
            text="Text to Find",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        self.entry_text = ctk.CTkEntry(
            section,
            placeholder_text="Enter word or phrase to highlight...",
            height=38,
            corner_radius=8,
            border_color="#374151",
            fg_color="#111115",
            font=ctk.CTkFont(size=13),
        )
        self.entry_text.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")
        self.entry_text.bind("<KeyRelease>", lambda _e: self._trigger_preview_update())

        last_text = self.config_manager.get("last_used_text", "")
        if last_text:
            self.entry_text.insert(0, str(last_text))

    def _build_visual_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)
        section.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            section,
            text="Visual Settings",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 10), sticky="w")

        self.var_dark = ctk.BooleanVar(value=bool(self.config_manager.get("default_dark_theme", False)))
        self.var_highlight = ctk.BooleanVar(value=bool(self.config_manager.get("default_highlight", True)))
        self.var_chromatic = ctk.BooleanVar(value=bool(self.config_manager.get("default_chromatic", False)))
        self.var_paper = ctk.BooleanVar(value=bool(self.config_manager.get("default_paper", False)))
        self.var_orientation = ctk.StringVar(value=str(self.config_manager.get("default_orientation", "16:9")))
        self.var_blur_type = ctk.StringVar(value=str(self.config_manager.get("default_blur_type", "None")))
        self.var_blur_intensity = ctk.StringVar(value=str(self.config_manager.get("default_blur_intensity", "Low")))

        init_size = self._clamp_float(self.config_manager.get("highlight_size_multiplier", 1.0), 1.0, 5.0, 1.0)
        self.var_highlight_size = ctk.DoubleVar(value=init_size)

        for var in (
            self.var_dark,
            self.var_highlight,
            self.var_chromatic,
            self.var_paper,
            self.var_orientation,
            self.var_blur_type,
            self.var_blur_intensity,
        ):
            var.trace_add("write", self._trigger_preview_update)

        checkbox_specs = [
            ("Dark Theme", self.var_dark, 1, 0),
            ("Text Highlight", self.var_highlight, 1, 1),
            ("Chromatic Aberration", self.var_chromatic, 2, 0),
            ("Paper Texture", self.var_paper, 2, 1),
        ]
        for label, var, r, c in checkbox_specs:
            ctk.CTkCheckBox(
                section,
                text=label,
                variable=var,
                font=ctk.CTkFont(size=13),
                checkbox_width=20,
                checkbox_height=20,
            ).grid(row=r, column=c, padx=16, pady=6, sticky="w")

        combo_specs = [
            ("Orientation", ["16:9", "9:16"], self.var_orientation, 3),
            ("Blur Type", ["None", "Gaussian", "Vertical", "Radial (Center Clear)"], self.var_blur_type, 4),
            ("Blur Intensity", ["Low", "Medium", "High"], self.var_blur_intensity, 5),
        ]
        for label, values, var, r in combo_specs:
            ctk.CTkLabel(section, text=label, font=ctk.CTkFont(size=13)).grid(
                row=r, column=0, padx=16, pady=6, sticky="w"
            )
            ctk.CTkComboBox(
                section,
                values=values,
                variable=var,
                state="readonly",
                height=32,
                corner_radius=8,
                border_color="#374151",
                fg_color="#111115",
            ).grid(row=r, column=1, padx=16, pady=6, sticky="ew")

        ctk.CTkLabel(section, text="Highlight Size", font=ctk.CTkFont(size=13)).grid(
            row=6, column=0, padx=16, pady=(8, 14), sticky="w"
        )

        hl_frame = ctk.CTkFrame(section, fg_color="transparent")
        hl_frame.grid(row=6, column=1, padx=16, pady=(8, 14), sticky="ew")
        hl_frame.grid_columnconfigure(0, weight=1)

        self.lbl_highlight_size = ctk.CTkLabel(
            hl_frame,
            text=f"{init_size:.1f}x",
            width=44,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.lbl_highlight_size.grid(row=0, column=1, padx=(8, 0))

        self.scale_highlight_size = ctk.CTkSlider(
            hl_frame,
            from_=1.0,
            to=5.0,
            number_of_steps=40,
            variable=self.var_highlight_size,
            command=self._on_highlight_slider_change,
            progress_color="#3b82f6",
            button_color="#3b82f6",
        )
        self.scale_highlight_size.grid(row=0, column=0, sticky="ew")

    def _build_speed_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            section,
            text="Playback & Export Speed",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        init_wps = self._clamp_float(self.config_manager.get("default_wps", 1.5), 0.5, 50.0, 1.5)
        self.var_wps = ctk.DoubleVar(value=init_wps)
        self.var_wps_text = ctk.StringVar(value=f"{init_wps:.1f}")

        row_frame = ctk.CTkFrame(section, fg_color="transparent")
        row_frame.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")
        row_frame.grid_columnconfigure(0, weight=1)

        self.scale_wps = ctk.CTkSlider(
            row_frame,
            from_=0.5,
            to=20.0,
            number_of_steps=39,
            variable=self.var_wps,
            command=self._on_wps_slider_change,
            progress_color="#10b981",
            button_color="#10b981",
        )
        self.scale_wps.grid(row=0, column=0, padx=(0, 10), sticky="ew")

        self.entry_wps = ctk.CTkEntry(
            row_frame,
            textvariable=self.var_wps_text,
            width=64,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.entry_wps.grid(row=0, column=1, padx=(0, 6))
        self.entry_wps.bind("<FocusOut>", lambda _e: self._sync_wps_from_entry())
        self.entry_wps.bind("<Return>", lambda _e: self._sync_wps_from_entry())

        ctk.CTkLabel(
            row_frame,
            text="wps",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#10b981",
        ).grid(row=0, column=2)

    def _build_audio_section(self, row: int) -> None:
        section = self._make_section(row)

        ctk.CTkLabel(
            section,
            text="Transition Audio (Optional)",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        audio_row = ctk.CTkFrame(section, fg_color="transparent")
        audio_row.grid(row=1, column=0, padx=16, pady=(0, 6), sticky="ew")
        audio_row.grid_columnconfigure(0, weight=1)

        self.entry_audio = ctk.CTkEntry(
            audio_row,
            placeholder_text="Select audio file (.mp3, .wav, .aac)...",
            height=34,
            corner_radius=8,
            border_color="#374151",
            fg_color="#111115",
            font=ctk.CTkFont(size=12),
        )
        self.entry_audio.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            audio_row,
            text="Browse",
            command=self.select_audio,
            fg_color="#8b5cf6",
            hover_color="#7c3aed",
            width=84,
            height=34,
            corner_radius=8,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            audio_row,
            text="Clear",
            command=self.clear_audio,
            fg_color="#374151",
            hover_color="#4b5563",
            width=64,
            height=34,
            corner_radius=8,
        ).grid(row=0, column=2)

        default_audio = self.config_manager.get_default_audio_path()
        if default_audio and os.path.exists(default_audio):
            self.entry_audio.insert(0, default_audio)

        ctk.CTkLabel(
            section,
            text="Played at each frame transition in the exported MP4",
            font=ctk.CTkFont(size=11),
            text_color="#9ca3af",
        ).grid(row=2, column=0, padx=16, pady=(0, 12), sticky="w")

    def _build_actions_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)
        section.grid_columnconfigure(1, weight=1)

        self.btn_preview = ctk.CTkButton(
            section,
            text="Open Live Preview",
            command=self._open_preview_window,
            fg_color="#f59e0b",
            hover_color="#d97706",
            text_color="#111111",
            height=40,
            corner_radius=8,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.btn_preview.grid(row=0, column=0, columnspan=2, padx=16, pady=(14, 8), sticky="ew")

        self.btn_save = ctk.CTkButton(
            section,
            text="Export Video (MP4)",
            command=self.save_to_file,
            fg_color="#10b981",
            hover_color="#059669",
            text_color="#0b1f17",
            height=40,
            corner_radius=8,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.btn_save.grid(row=1, column=0, padx=(16, 6), pady=(0, 14), sticky="ew")

        self.btn_quick_cmd = ctk.CTkButton(
            section,
            text="Save Quick Command",
            command=self._save_to_quick_command,
            fg_color="#8b5cf6",
            hover_color="#7c3aed",
            height=40,
            corner_radius=8,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.btn_quick_cmd.grid(row=1, column=1, padx=(6, 16), pady=(0, 14), sticky="ew")

    def _build_status_bar(self, row: int) -> None:
        status_frame = self._make_section(row, pady=(0, 4))
        self.lbl_status = ctk.CTkLabel(
            status_frame,
            text="Ready",
            font=ctk.CTkFont(size=12),
            text_color="#9ca3af",
            anchor="w",
        )
        self.lbl_status.grid(row=0, column=0, padx=16, pady=10, sticky="ew")

    @staticmethod
    def _clamp_float(value, low: float, high: float, default: float) -> float:
        try:
            num = float(value)
            return max(low, min(high, num))
        except (TypeError, ValueError):
            return default

    def _on_highlight_slider_change(self, value: float) -> None:
        self.lbl_highlight_size.configure(text=f"{float(value):.1f}x")
        self._trigger_preview_update()

    def _on_wps_slider_change(self, value: float) -> None:
        self.var_wps_text.set(f"{float(value):.1f}")

    def _sync_wps_from_entry(self) -> float:
        val = self._clamp_float(self.var_wps_text.get(), 0.5, 50.0, 1.5)
        self.var_wps.set(min(val, 20.0))
        self.var_wps_text.set(f"{val:g}")
        return val

    def _get_wps(self) -> float:
        return self._clamp_float(self.var_wps_text.get(), 0.5, 50.0, float(self.var_wps.get()))

    def _load_saved_settings(self) -> None:
        geometry = self.config_manager.get("window_geometry")
        if isinstance(geometry, str) and "x" in geometry:
            try:
                self.root.geometry(geometry)
            except Exception:
                pass

        recent_pdfs = [p for p in self.config_manager.get_recent_pdfs() if os.path.exists(p)]
        if recent_pdfs:
            self.pdf_files = recent_pdfs[:5]
            self.lbl_file_count.configure(text=f"{len(self.pdf_files)} recent PDF(s) loaded")

    def select_pdfs(self) -> None:
        files = filedialog.askopenfilenames(filetypes=[("PDF Files", "*.pdf")])
        if not files:
            return

        self.pdf_files = list(files)
        self.lbl_file_count.configure(text=f"{len(self.pdf_files)} file(s) selected")
        for pdf_file in self.pdf_files:
            self.config_manager.add_recent_pdf(pdf_file)

        self._last_settings_hash = None
        self._trigger_preview_update()

    def select_audio(self) -> None:
        file_path = filedialog.askopenfilename(filetypes=[("Audio Files", "*.mp3 *.wav *.aac *.ogg")])
        if file_path:
            self.entry_audio.delete(0, "end")
            self.entry_audio.insert(0, file_path)
            self.config_manager.set_default_audio_path(file_path)

    def clear_audio(self) -> None:
        self.entry_audio.delete(0, "end")
        self.config_manager.set_default_audio_path("")

    def get_settings(self) -> dict:
        return {
            "dark_theme": bool(self.var_dark.get()),
            "highlight": bool(self.var_highlight.get()),
            "chromatic": bool(self.var_chromatic.get()),
            "paper": bool(self.var_paper.get()),
            "orientation": self.var_orientation.get(),
            "blur_type": self.var_blur_type.get(),
            "blur_intensity": self.var_blur_intensity.get(),
            "size_multiplier": round(float(self.var_highlight_size.get()), 2),
        }

    def update_status(self, msg: str) -> None:
        if not self._is_closing:
            self.lbl_status.configure(text=msg)

    def _open_preview_window(self) -> None:
        if self.preview_window and self.preview_window.winfo_exists():
            self.preview_window.lift()
            return

        self.preview_window = ctk.CTkToplevel(self.root)
        self.preview_window.title("Live Preview")
        self.preview_window.geometry("640x480")
        self.preview_window.minsize(320, 240)

        main_x = self.root.winfo_x()
        main_y = self.root.winfo_y()
        main_w = self.root.winfo_width()
        self.preview_window.geometry(f"+{main_x + main_w + 16}+{main_y}")

        canvas_frame = ctk.CTkFrame(self.preview_window, fg_color="#111115")
        canvas_frame.pack(expand=True, fill="both", padx=10, pady=10)

        self.preview_canvas_label = ctk.CTkLabel(
            canvas_frame,
            text="Select PDFs and enter search text to preview",
            text_color="#9ca3af",
        )
        self.preview_canvas_label.pack(expand=True, fill="both")

        self.preview_window.protocol("WM_DELETE_WINDOW", self._on_preview_window_close)
        self.preview_window.bind("<Configure>", self._on_preview_resize)

        self._last_settings_hash = None
        self._schedule_preview_update()

    def _on_preview_resize(self, event=None) -> None:
        if event and event.widget != self.preview_window:
            return
        self._last_preview_size = None

    def _on_preview_window_close(self) -> None:
        self.preview_running = False
        if self._playback_after_id is not None and self.preview_window and self.preview_window.winfo_exists():
            try:
                self.preview_window.after_cancel(self._playback_after_id)
            except Exception:
                pass
        self._playback_after_id = None

        if self._preview_cancel_event is not None:
            self._preview_cancel_event.set()

        if self.preview_window and self.preview_window.winfo_exists():
            self.preview_window.destroy()
        self.preview_window = None
        self.preview_canvas_label = None
        self._preview_tk_frames = []

    def _trigger_preview_update(self, *_args) -> None:
        if self.preview_window and self.preview_window.winfo_exists():
            self._schedule_preview_update()

    def _schedule_preview_update(self) -> None:
        if self._is_closing:
            return
        if self._preview_debounce_id is not None:
            try:
                self.root.after_cancel(self._preview_debounce_id)
            except Exception:
                pass
        if self._preview_cancel_event is not None:
            self._preview_cancel_event.set()
        self._preview_debounce_id = self.root.after(self.PREVIEW_DEBOUNCE_MS, self._start_preview_update)

    def _hash_settings(self, settings: dict, text: str) -> str:
        payload = f"{text}|{sorted(settings.items())}|{self.pdf_files[:1]}"
        return hashlib.md5(payload.encode("utf-8")).hexdigest()

    def _start_preview_update(self) -> None:
        self._preview_debounce_id = None
        if self._is_closing or not self.preview_window or not self.preview_window.winfo_exists():
            return

        text = self.entry_text.get().strip()
        if not self.pdf_files or not text:
            self.preview_running = False
            self.preview_frames = []
            self._preview_tk_frames = []
            if self.preview_canvas_label:
                self.preview_canvas_label.configure(image=None, text="Select PDFs and enter search text to preview")
            return

        current_settings = self.get_settings()
        settings_hash = self._hash_settings(current_settings, text)
        if settings_hash == self._last_settings_hash:
            return
        self._last_settings_hash = settings_hash

        if self._preview_cancel_event is not None:
            self._preview_cancel_event.set()

        self._preview_job_id += 1
        job_id = self._preview_job_id
        cancel_event = threading.Event()
        self._preview_cancel_event = cancel_event

        self.update_status("Updating preview...")
        threading.Thread(
            target=self._generate_preview_worker,
            args=(job_id, cancel_event, text, current_settings, settings_hash),
            daemon=True,
        ).start()

    def _generate_preview_worker(
        self,
        job_id: int,
        cancel_event: threading.Event,
        text: str,
        settings: dict,
        cache_key: str,
    ) -> None:
        try:
            if cache_key in self._preview_cache:
                frames = self._preview_cache[cache_key]
                cached = True
            else:
                preview_settings = settings.copy()
                preview_settings["preview_mode"] = True
                frames = self.pdf_processor.get_frames(
                    self.pdf_files[:1],
                    text,
                    preview_settings,
                    cancel_event=cancel_event,
                )
                cached = False

            if cancel_event.is_set() or self._is_closing:
                return

            self.root.after(0, lambda: self._apply_preview_result(job_id, cache_key, frames, cached))
        except Exception as e:
            if not cancel_event.is_set() and not self._is_closing:
                self.root.after(0, lambda err=str(e): self.update_status(f"Preview error: {err}"))

    def _apply_preview_result(
        self,
        job_id: int,
        cache_key: str,
        frames: List[Image.Image],
        cached: bool,
    ) -> None:
        if job_id != self._preview_job_id or self._is_closing:
            return
        if not self.preview_window or not self.preview_window.winfo_exists():
            return

        if frames and not cached:
            if len(self._preview_cache) >= self.MAX_PREVIEW_CACHE:
                oldest = next(iter(self._preview_cache))
                del self._preview_cache[oldest]
            self._preview_cache[cache_key] = frames

        self.preview_frames = frames
        self._preview_tk_frames = []
        self._last_preview_size = None

        if not frames:
            self.preview_running = False
            self.update_status("No matches found")
            if self.preview_canvas_label:
                self.preview_canvas_label.configure(image=None, text="No matches found\nTry different text or PDFs")
            return

        suffix = " (cached)" if cached else ""
        self.update_status(f"Preview ready: {len(frames)} frame(s){suffix}")
        self._start_preview_playback()

    def _start_preview_playback(self) -> None:
        if not self.preview_frames or not self.preview_window or not self.preview_window.winfo_exists():
            return

        if self._playback_after_id is not None:
            try:
                self.preview_window.after_cancel(self._playback_after_id)
            except Exception:
                pass
            self._playback_after_id = None

        self.preview_running = True
        self.current_frame_idx = 0
        self._play_next_frame()

    def _play_next_frame(self) -> None:
        if (
            self._is_closing
            or not self.preview_running
            or not self.preview_window
            or not self.preview_window.winfo_exists()
            or not self.preview_frames
        ):
            return

        current_size = (self.preview_window.winfo_width(), self.preview_window.winfo_height())
        if not self._preview_tk_frames or current_size != self._last_preview_size:
            self._resize_preview_frames(current_size)

        if self._preview_tk_frames and self.preview_canvas_label:
            idx = self.current_frame_idx % len(self._preview_tk_frames)
            tk_img = self._preview_tk_frames[idx]
            self.preview_canvas_label.configure(image=tk_img, text="")
            self.preview_canvas_label.image = tk_img
            self.current_frame_idx = (idx + 1) % len(self._preview_tk_frames)

        delay_ms = max(20, int((1.0 / self._get_wps()) * 1000))
        self._playback_after_id = self.preview_window.after(delay_ms, self._play_next_frame)

    def _resize_preview_frames(self, win_size: Tuple[int, int]) -> None:
        if not self.preview_frames:
            return

        avail_w = max(240, win_size[0] - 32)
        avail_h = max(180, win_size[1] - 32)

        orientation = self.var_orientation.get()
        ratio = 16.0 / 9.0 if orientation == "16:9" else 9.0 / 16.0

        display_w = int(avail_h * ratio)
        display_h = avail_h
        if display_w > avail_w:
            display_w = avail_w
            display_h = max(1, int(avail_w / ratio))

        self._last_preview_size = win_size
        self._preview_tk_frames = [
            ctk.CTkImage(light_image=img, dark_image=img, size=(display_w, display_h))
            for img in self.preview_frames
        ]

    def _save_to_quick_command(self) -> None:
        try:
            gui_settings = {
                "last_used_text": self.entry_text.get(),
                "default_orientation": self.var_orientation.get(),
                "default_wps": self._get_wps(),
                "default_dark_theme": self.var_dark.get(),
                "default_highlight": self.var_highlight.get(),
                "default_chromatic": self.var_chromatic.get(),
                "default_paper": self.var_paper.get(),
                "default_blur_type": self.var_blur_type.get(),
                "default_blur_intensity": self.var_blur_intensity.get(),
                "highlight_size_multiplier": float(self.var_highlight_size.get()),
                "default_audio": self.entry_audio.get().strip(),
            }

            if QuickCommandConfig.save_from_gui(gui_settings):
                self.update_status("Saved preset to quickcommand.txt")
                messagebox.showinfo(
                    "Saved",
                    "Settings saved to quickcommand.txt.\nRun CLI mode with: paper-animator --cli",
                )
            else:
                self.update_status("Failed to save quickcommand.txt")
        except Exception as e:
            self.update_status(f"Error saving quick command: {e}")

    def save_current_settings(self) -> None:
        self.config_manager.update_settings(
            {
                "last_used_text": self.entry_text.get(),
                "default_orientation": self.var_orientation.get(),
                "default_wps": self._get_wps(),
                "default_dark_theme": self.var_dark.get(),
                "default_highlight": self.var_highlight.get(),
                "default_chromatic": self.var_chromatic.get(),
                "default_paper": self.var_paper.get(),
                "default_blur_type": self.var_blur_type.get(),
                "default_blur_intensity": self.var_blur_intensity.get(),
                "highlight_size_multiplier": float(self.var_highlight_size.get()),
                "window_geometry": self.root.geometry(),
            }
        )

    def save_to_file(self) -> None:
        if not self.pdf_files:
            messagebox.showwarning("No PDFs", "Please select at least one PDF file first.")
            return

        search_text = self.entry_text.get().strip()
        if not search_text:
            messagebox.showwarning("No Search Text", "Please enter text to find and highlight.")
            return

        output_file = filedialog.asksaveasfilename(
            defaultextension=".mp4",
            filetypes=[("MP4 Video", "*.mp4")],
        )
        if not output_file:
            return

        pdf_paths = list(self.pdf_files)
        settings = self.get_settings()
        settings["preview_mode"] = False
        audio_file = self.entry_audio.get().strip() or None
        wps = self._get_wps()

        self.btn_save.configure(state="disabled")
        self.btn_preview.configure(state="disabled")
        self.update_status("Rendering full-resolution frames...")

        threading.Thread(
            target=self._render_video_worker,
            args=(pdf_paths, search_text, settings, output_file, audio_file, wps),
            daemon=True,
        ).start()

    def _render_video_worker(
        self,
        pdf_paths: List[str],
        search_text: str,
        settings: dict,
        output_path: str,
        audio_path: Optional[str],
        wps: float,
    ) -> None:
        try:
            frames = self.pdf_processor.get_frames(
                pdf_paths,
                search_text,
                settings,
                progress_callback=lambda msg: self.root.after(0, lambda m=msg: self.update_status(m)),
            )

            if not frames:
                self.root.after(0, lambda: messagebox.showwarning("No Matches", "No occurrences of the text were found."))
                return

            self.root.after(0, lambda n=len(frames): self.update_status(f"Encoding {n} frames to MP4..."))
            success = self.video_renderer.save_video(frames, output_path, audio_path=audio_path, wps=wps)

            if success:
                self.root.after(0, lambda: self.config_manager.add_recent_output(output_path))
                self.root.after(
                    0,
                    lambda: messagebox.showinfo("Success", f"Video saved to:\n{output_path}\nSpeed: {wps} wps"),
                )
            else:
                self.root.after(0, lambda: messagebox.showerror("Error", "Failed to render video."))
        except Exception as e:
            self.root.after(0, lambda err=str(e): messagebox.showerror("Error", err))
        finally:
            self.root.after(0, self._on_render_finished)

    def _on_render_finished(self) -> None:
        if self._is_closing:
            return
        self.update_status("Ready")
        self.btn_save.configure(state="normal")
        self.btn_preview.configure(state="normal")

    def shutdown(self) -> None:
        self._is_closing = True
        try:
            self.save_current_settings()
        except Exception:
            pass

        if self._preview_debounce_id is not None:
            try:
                self.root.after_cancel(self._preview_debounce_id)
            except Exception:
                pass
        if self._preview_cancel_event is not None:
            self._preview_cancel_event.set()
        self.pdf_processor.stop_processing()
        self._on_preview_window_close()


def launch_gui() -> int:
    """Launch the CustomTkinter desktop GUI."""
    try:
        root = ctk.CTk()
        app = GUIController(root)

        def on_closing() -> None:
            app.shutdown()
            root.destroy()

        root.protocol("WM_DELETE_WINDOW", on_closing)
        logger.info("Starting Paper Animator...")
        root.mainloop()
        return 0
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
        return 0
    except Exception as e:
        error_msg = f"An unexpected error occurred: {e}"
        logger.exception(error_msg)
        try:
            messagebox.showerror("Application Error", error_msg)
        except Exception:
            print(error_msg, file=sys.stderr)
        return 1
