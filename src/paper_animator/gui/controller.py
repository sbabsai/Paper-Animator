import hashlib
import logging
import os
from pathlib import Path
import sys
import threading
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image

from paper_animator.config import ConfigManager, QuickCommandConfig
from paper_animator.core import (
    ACCESSIBLE_PRESETS,
    PDFProcessor,
    VideoRenderer,
    check_photosensitive_warning,
    download_pdf_url,
    evaluate_contrast,
    get_preset,
    parse_color,
    write_subtitles,
)

logger = logging.getLogger(__name__)

# Theme-adaptive (light, dark) color pairs for CustomTkinter accessibility
BG_ROOT = ("#f8fafc", "#0d0d0f")
BG_SECTION = ("#ffffff", "#17171b")
BORDER_SECTION = ("#cbd5e1", "#2c2c34")
BG_INPUT = ("#f1f5f9", "#111115")
BORDER_INPUT = ("#94a3b8", "#374151")
TEXT_PRIMARY = ("#0f172a", "#ffffff")
TEXT_MUTED = ("#475569", "#9ca3af")
TEXT_WARN = ("#92400e", "#fcd34d")


class GUIController:
    """Main GUI controller for Paper Animator."""

    PREVIEW_DEBOUNCE_MS = 400
    MAX_PREVIEW_CACHE = 3

    def __init__(self, root: ctk.CTk):
        self.root = root
        self.root.title("Paper Animator")

        self.config_manager = ConfigManager()
        appearance = str(self.config_manager.get("appearance_mode", "System"))
        if appearance not in ("System", "Light", "Dark"):
            appearance = "System"
        ctk.set_appearance_mode(appearance)
        ctk.set_default_color_theme("dark-blue")

        scale_str = str(self.config_manager.get("ui_scale", "100%"))
        self._apply_ui_scale(scale_str, persist=False)

        self.pdf_processor = PDFProcessor()
        self.video_renderer = VideoRenderer()

        self.pdf_files: List[str] = []
        self.selected_match_indices: Optional[List[int]] = None
        self.preview_frames: List[Image.Image] = []
        self._preview_tk_frames: List[ctk.CTkImage] = []
        self._last_preview_size: Optional[Tuple[int, int]] = None

        self.preview_window: Optional[ctk.CTkToplevel] = None
        self.preview_canvas_label: Optional[ctk.CTkLabel] = None
        self.preview_status_label: Optional[ctk.CTkLabel] = None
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
        self._bind_shortcuts()
        self._load_saved_settings()
        self._update_contrast_indicator()
        self._update_photosensitive_warning()

    def _configure_window(self) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        width = max(620, min(int(screen_w * 0.58), 820))
        height = max(620, min(int(screen_h * 0.85), 920))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)

        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(540, 540)
        self.root.configure(fg_color=BG_ROOT)
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

    def _apply_ui_scale(self, scale_label: str, persist: bool = True) -> None:
        mapping = {"85%": 0.85, "100%": 1.0, "115%": 1.15, "130%": 1.3}
        factor = mapping.get(scale_label, 1.0)
        try:
            ctk.set_widget_scaling(factor)
        except Exception:
            pass
        if persist:
            self.config_manager.set("ui_scale", scale_label)

    def _on_appearance_change(self, mode: str) -> None:
        if mode in ("System", "Light", "Dark"):
            ctk.set_appearance_mode(mode)
            self.config_manager.set("appearance_mode", mode)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-o>", lambda _e: self.select_pdfs())
        self.root.bind("<Control-O>", lambda _e: self.select_pdfs())
        self.root.bind("<Control-p>", lambda _e: self._open_preview_window())
        self.root.bind("<Control-P>", lambda _e: self._open_preview_window())
        self.root.bind("<Control-e>", lambda _e: self.save_to_file())
        self.root.bind("<Control-E>", lambda _e: self.save_to_file())
        self.root.bind("<Control-m>", lambda _e: self._open_match_curator())

    def _make_section(self, row: int, pady: Tuple[int, int] = (0, 10)) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(
            self.scroll_frame,
            fg_color=BG_SECTION,
            border_color=BORDER_SECTION,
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
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text="Highlight searched text across PDFs & arXiv papers (Ctrl+O Open · Ctrl+P Preview · Ctrl+E Export)",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        a11y_controls = ctk.CTkFrame(header, fg_color="transparent")
        a11y_controls.grid(row=0, column=1, rowspan=2, sticky="e")

        self.var_appearance = ctk.StringVar(value=str(self.config_manager.get("appearance_mode", "System")))
        ctk.CTkComboBox(
            a11y_controls,
            values=["System", "Light", "Dark"],
            variable=self.var_appearance,
            command=self._on_appearance_change,
            state="readonly",
            width=96,
            height=30,
        ).grid(row=0, column=0, padx=(0, 6))

        self.var_ui_scale = ctk.StringVar(value=str(self.config_manager.get("ui_scale", "100%")))
        ctk.CTkComboBox(
            a11y_controls,
            values=["85%", "100%", "115%", "130%"],
            variable=self.var_ui_scale,
            command=lambda val: self._apply_ui_scale(val, persist=True),
            state="readonly",
            width=82,
            height=30,
        ).grid(row=0, column=1)

    def _build_file_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(section, fg_color="transparent")
        top.grid(row=0, column=0, padx=16, pady=(12, 8), sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            top,
            text="PDF Documents & arXiv URLs",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        self.lbl_file_count = ctk.CTkLabel(
            top,
            text="No files selected",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            anchor="e",
        )
        self.lbl_file_count.grid(row=0, column=1, sticky="e")

        browse_row = ctk.CTkFrame(section, fg_color="transparent")
        browse_row.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        browse_row.grid_columnconfigure(1, weight=1)

        self.btn_files = ctk.CTkButton(
            browse_row,
            text="Browse PDFs",
            command=self.select_pdfs,
            fg_color="#3b82f6",
            hover_color="#2563eb",
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.btn_files.grid(row=0, column=0, padx=(0, 8))

        self.entry_url = ctk.CTkEntry(
            browse_row,
            placeholder_text="Paste arXiv ID (1706.03762) or PDF URL...",
            height=34,
            corner_radius=8,
            border_color=BORDER_INPUT,
            fg_color=BG_INPUT,
            font=ctk.CTkFont(size=12),
        )
        self.entry_url.grid(row=0, column=1, padx=(0, 8), sticky="ew")
        self.entry_url.bind("<Return>", lambda _e: self.add_pdf_from_url())

        self.btn_fetch_url = ctk.CTkButton(
            browse_row,
            text="Add URL",
            command=self.add_pdf_from_url,
            fg_color="#6366f1",
            hover_color="#4f46e5",
            width=84,
            height=34,
            corner_radius=8,
        )
        self.btn_fetch_url.grid(row=0, column=2)

        self.file_list_frame = ctk.CTkFrame(section, fg_color="transparent")
        self.file_list_frame.grid(row=2, column=0, padx=16, pady=(0, 12), sticky="ew")
        self.file_list_frame.grid_columnconfigure(0, weight=1)

    def _refresh_file_list_ui(self) -> None:
        for child in self.file_list_frame.winfo_children():
            child.destroy()

        if not self.pdf_files:
            self.lbl_file_count.configure(text="No files selected")
            return

        self.lbl_file_count.configure(text=f"{len(self.pdf_files)} PDF(s) loaded")
        for idx, path in enumerate(self.pdf_files):
            item = ctk.CTkFrame(self.file_list_frame, fg_color=BG_INPUT, corner_radius=8)
            item.grid(row=idx, column=0, pady=2, sticky="ew")
            item.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                item,
                text=f"{idx + 1}. {os.path.basename(path)}",
                font=ctk.CTkFont(size=12),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, padx=(10, 6), pady=4, sticky="ew")

            ctk.CTkButton(
                item,
                text="↑",
                width=28,
                height=24,
                command=lambda i=idx: self._move_pdf(i, -1),
                state="normal" if idx > 0 else "disabled",
            ).grid(row=0, column=1, padx=2, pady=4)

            ctk.CTkButton(
                item,
                text="↓",
                width=28,
                height=24,
                command=lambda i=idx: self._move_pdf(i, 1),
                state="normal" if idx < len(self.pdf_files) - 1 else "disabled",
            ).grid(row=0, column=2, padx=2, pady=4)

            ctk.CTkButton(
                item,
                text="✕",
                width=28,
                height=24,
                fg_color="#dc2626",
                hover_color="#b91c1c",
                command=lambda i=idx: self._remove_pdf(i),
            ).grid(row=0, column=3, padx=(2, 6), pady=4)

    def _move_pdf(self, idx: int, delta: int) -> None:
        nxt = idx + delta
        if 0 <= nxt < len(self.pdf_files):
            self.pdf_files[idx], self.pdf_files[nxt] = self.pdf_files[nxt], self.pdf_files[idx]
            self.selected_match_indices = None
            self._last_settings_hash = None
            self._refresh_file_list_ui()
            self._trigger_preview_update()

    def _remove_pdf(self, idx: int) -> None:
        if 0 <= idx < len(self.pdf_files):
            self.pdf_files.pop(idx)
            self.selected_match_indices = None
            self._last_settings_hash = None
            self._refresh_file_list_ui()
            self._trigger_preview_update()

    def add_pdf_from_url(self) -> None:
        url = self.entry_url.get().strip()
        if not url:
            return
        self.btn_fetch_url.configure(state="disabled")
        self.update_status(f"Downloading {url}...")

        def _worker() -> None:
            try:
                local_path = download_pdf_url(url)
                self.root.after(0, lambda p=str(local_path): self._on_url_downloaded(p))
            except Exception as exc:
                self.root.after(0, lambda err=str(exc): self._on_url_error(err))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_url_downloaded(self, path: str) -> None:
        self.btn_fetch_url.configure(state="normal")
        self.entry_url.delete(0, "end")
        if path not in self.pdf_files:
            self.pdf_files.append(path)
        self.config_manager.add_recent_pdf(path)
        self.selected_match_indices = None
        self._last_settings_hash = None
        self._refresh_file_list_ui()
        self.update_status(f"Added PDF: {os.path.basename(path)}")
        self._trigger_preview_update()

    def _on_url_error(self, err: str) -> None:
        self.btn_fetch_url.configure(state="normal")
        self.update_status(f"Download failed: {err}")
        messagebox.showerror("Download Error", err)

    def _build_text_section(self, row: int) -> None:
        section = self._make_section(row)

        ctk.CTkLabel(
            section,
            text="Text to Find & Match Options",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        search_row = ctk.CTkFrame(section, fg_color="transparent")
        search_row.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        search_row.grid_columnconfigure(0, weight=1)

        self.entry_text = ctk.CTkEntry(
            search_row,
            placeholder_text="Enter word, phrase, or regex to highlight...",
            height=36,
            corner_radius=8,
            border_color=BORDER_INPUT,
            fg_color=BG_INPUT,
            font=ctk.CTkFont(size=13),
        )
        self.entry_text.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self.entry_text.bind("<KeyRelease>", lambda _e: self._on_search_criteria_changed())

        ctk.CTkButton(
            search_row,
            text="Curate Matches",
            command=self._open_match_curator,
            fg_color="#0ea5e9",
            hover_color="#0284c7",
            width=126,
            height=36,
            corner_radius=8,
        ).grid(row=0, column=1)

        last_text = self.config_manager.get("last_used_text", "")
        if last_text:
            self.entry_text.insert(0, str(last_text))

        opts_row = ctk.CTkFrame(section, fg_color="transparent")
        opts_row.grid(row=2, column=0, padx=16, pady=(0, 12), sticky="ew")

        self.var_whole_word = ctk.BooleanVar(value=bool(self.config_manager.get("default_whole_word", False)))
        self.var_case_sensitive = ctk.BooleanVar(value=bool(self.config_manager.get("default_case_sensitive", False)))
        self.var_regex = ctk.BooleanVar(value=bool(self.config_manager.get("default_regex", False)))

        for col, (lbl, var) in enumerate(
            [
                ("Whole word", self.var_whole_word),
                ("Case sensitive", self.var_case_sensitive),
                ("Regex", self.var_regex),
            ]
        ):
            var.trace_add("write", lambda *_a: self._on_search_criteria_changed())
            ctk.CTkCheckBox(
                opts_row,
                text=lbl,
                variable=var,
                font=ctk.CTkFont(size=12),
                checkbox_width=18,
                checkbox_height=18,
            ).grid(row=0, column=col, padx=(0, 16), sticky="w")

        self.lbl_curation_status = ctk.CTkLabel(
            opts_row,
            text="All matches included",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        self.lbl_curation_status.grid(row=0, column=3, sticky="e")
        opts_row.grid_columnconfigure(3, weight=1)

    def _on_search_criteria_changed(self) -> None:
        self.selected_match_indices = None
        if hasattr(self, "lbl_curation_status"):
            self.lbl_curation_status.configure(text="All matches included")
        self._trigger_preview_update()

    def _open_match_curator(self) -> None:
        if not self.pdf_files:
            messagebox.showwarning("No PDFs", "Please select or fetch at least one PDF first.")
            return
        text = self.entry_text.get().strip()
        if not text:
            messagebox.showwarning("No Search Text", "Please enter text to search first.")
            return

        try:
            result = self.pdf_processor.search_pdfs(
                self.pdf_files,
                text,
                max_matches=200,
                context_chars=120,
                whole_word=bool(self.var_whole_word.get()),
                case_sensitive=bool(self.var_case_sensitive.get()),
                regex=bool(self.var_regex.get()),
            )
        except ValueError as exc:
            messagebox.showerror("Search Error", str(exc))
            return

        warnings = [f.warning for f in result.files if f.warning]
        if warnings:
            messagebox.showwarning("PDF Warning", "\n".join(warnings))

        if not result.matches:
            messagebox.showinfo("No Matches", f"No matches found for '{text}'.")
            return

        win = ctk.CTkToplevel(self.root)
        win.title(f"Curate Matches ({result.total_matches} found)")
        win.geometry("680x500")
        win.grid_columnconfigure(0, weight=1)
        win.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(win, fg_color="transparent")
        top.grid(row=0, column=0, padx=14, pady=(12, 6), sticky="ew")
        ctk.CTkLabel(
            top,
            text="Uncheck noisy hits (headers, footnotes, references) before previewing or exporting:",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(side="left")

        scroll = ctk.CTkScrollableFrame(win)
        scroll.grid(row=1, column=0, padx=14, pady=6, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        current_set = (
            set(self.selected_match_indices)
            if self.selected_match_indices is not None
            else {m.index for m in result.matches}
        )
        vars_by_idx: List[Tuple[int, ctk.BooleanVar]] = []
        for row_i, m in enumerate(result.matches):
            v = ctk.BooleanVar(value=(m.index in current_set))
            vars_by_idx.append((m.index, v))
            snippet = (m.context or "(no snippet)")[:95]
            ctk.CTkCheckBox(
                scroll,
                text=f"#{m.index} [{m.file} p.{m.page}] {snippet}",
                variable=v,
                font=ctk.CTkFont(size=12),
            ).grid(row=row_i, column=0, padx=6, pady=4, sticky="w")

        footer = ctk.CTkFrame(win, fg_color="transparent")
        footer.grid(row=2, column=0, padx=14, pady=(6, 12), sticky="ew")

        def select_all() -> None:
            for _idx, v in vars_by_idx:
                v.set(True)

        def select_none() -> None:
            for _idx, v in vars_by_idx:
                v.set(False)

        def apply_selection() -> None:
            chosen = [idx for idx, v in vars_by_idx if v.get()]
            if not chosen:
                messagebox.showwarning("None Selected", "Select at least one match.")
                return
            self.selected_match_indices = chosen
            self.lbl_curation_status.configure(text=f"{len(chosen)} / {len(result.matches)} curated")
            self._last_settings_hash = None
            win.destroy()
            self._trigger_preview_update()

        ctk.CTkButton(footer, text="Select All", width=90, command=select_all).pack(side="left", padx=(0, 6))
        ctk.CTkButton(footer, text="Select None", width=96, command=select_none).pack(side="left")
        ctk.CTkButton(
            footer, text="Apply Selection", fg_color="#10b981", hover_color="#059669", command=apply_selection
        ).pack(side="right")

    def _build_visual_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)
        section.grid_columnconfigure(1, weight=1)

        header_row = ctk.CTkFrame(section, fg_color="transparent")
        header_row.grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 8), sticky="ew")
        header_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header_row,
            text="Visual Style & Accessibility",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        self.lbl_contrast = ctk.CTkLabel(
            header_row,
            text="Contrast: —",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#10b981",
        )
        self.lbl_contrast.grid(row=0, column=1, sticky="e")

        # Accessible Preset selector
        ctk.CTkLabel(section, text="Style Preset", font=ctk.CTkFont(size=13), text_color=TEXT_PRIMARY).grid(
            row=1, column=0, padx=16, pady=6, sticky="w"
        )
        preset_names = ["Custom"] + list(ACCESSIBLE_PRESETS.keys())
        self.var_preset = ctk.StringVar(value="Custom")
        ctk.CTkComboBox(
            section,
            values=preset_names,
            variable=self.var_preset,
            command=self._apply_style_preset,
            state="readonly",
            height=32,
            corner_radius=8,
            border_color=BORDER_INPUT,
            fg_color=BG_INPUT,
        ).grid(row=1, column=1, padx=16, pady=6, sticky="ew")

        self.var_dark = ctk.BooleanVar(value=bool(self.config_manager.get("default_dark_theme", False)))
        self.var_highlight = ctk.BooleanVar(value=bool(self.config_manager.get("default_highlight", True)))
        self.var_chromatic = ctk.BooleanVar(value=bool(self.config_manager.get("default_chromatic", False)))
        self.var_paper = ctk.BooleanVar(value=bool(self.config_manager.get("default_paper", False)))
        self.var_citation = ctk.BooleanVar(value=bool(self.config_manager.get("default_show_citation", False)))
        self.var_orientation = ctk.StringVar(value=str(self.config_manager.get("default_orientation", "16:9")))
        self.var_blur_type = ctk.StringVar(value=str(self.config_manager.get("default_blur_type", "None")))
        self.var_blur_intensity = ctk.StringVar(value=str(self.config_manager.get("default_blur_intensity", "Low")))

        self.var_bg_color = ctk.StringVar(value=str(self.config_manager.get("default_bg_color", "")))
        self.var_text_color = ctk.StringVar(value=str(self.config_manager.get("default_text_color", "")))
        self.var_hl_color = ctk.StringVar(value=str(self.config_manager.get("default_highlight_color", "")))

        init_size = self._clamp_float(self.config_manager.get("highlight_size_multiplier", 1.0), 1.0, 5.0, 1.0)
        self.var_highlight_size = ctk.DoubleVar(value=init_size)
        init_opacity = self._clamp_float(self.config_manager.get("default_highlight_opacity", 0.45), 0.0, 1.0, 0.45)
        self.var_hl_opacity = ctk.DoubleVar(value=init_opacity)
        init_zoom = self._clamp_float(self.config_manager.get("default_zoom", 4.0), 1.5, 8.0, 4.0)
        self.var_zoom = ctk.DoubleVar(value=init_zoom)

        for var in (
            self.var_dark,
            self.var_highlight,
            self.var_chromatic,
            self.var_paper,
            self.var_citation,
            self.var_orientation,
            self.var_blur_type,
            self.var_blur_intensity,
        ):
            var.trace_add("write", self._on_visual_setting_changed)

        checkbox_specs = [
            ("Dark Theme", self.var_dark, 2, 0),
            ("Text Highlight", self.var_highlight, 2, 1),
            ("Chromatic Aberration", self.var_chromatic, 3, 0),
            ("Paper Texture", self.var_paper, 3, 1),
            ("Citation / Page Badge", self.var_citation, 4, 0),
        ]
        for label, var, r, c in checkbox_specs:
            ctk.CTkCheckBox(
                section,
                text=label,
                variable=var,
                font=ctk.CTkFont(size=13),
                checkbox_width=20,
                checkbox_height=20,
            ).grid(row=r, column=c, padx=16, pady=5, sticky="w")

        color_row = ctk.CTkFrame(section, fg_color="transparent")
        color_row.grid(row=5, column=0, columnspan=2, padx=16, pady=6, sticky="ew")
        for col, (lbl, var, placeholder) in enumerate(
            [
                ("BG Color", self.var_bg_color, "cream / #f5ebd6"),
                ("Text Color", self.var_text_color, "black / #1e293b"),
                ("Highlight Color", self.var_hl_color, "yellow / #fde047"),
            ]
        ):
            color_row.grid_columnconfigure(col, weight=1)
            ctk.CTkLabel(color_row, text=lbl, font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else 6, 0)
            )
            entry = ctk.CTkEntry(
                color_row,
                textvariable=var,
                placeholder_text=placeholder,
                height=30,
                corner_radius=8,
                border_color=BORDER_INPUT,
                fg_color=BG_INPUT,
                font=ctk.CTkFont(size=12),
            )
            entry.grid(row=1, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0))
            entry.bind("<FocusOut>", lambda _e: self._on_visual_setting_changed())
            entry.bind("<Return>", lambda _e: self._on_visual_setting_changed())

        combo_specs = [
            ("Orientation", ["16:9", "9:16"], self.var_orientation, 6),
            ("Blur Type", ["None", "Gaussian", "Vertical", "Radial (Center Clear)"], self.var_blur_type, 7),
            ("Blur Intensity", ["Low", "Medium", "High"], self.var_blur_intensity, 8),
        ]
        for label, values, var, r in combo_specs:
            ctk.CTkLabel(section, text=label, font=ctk.CTkFont(size=13), text_color=TEXT_PRIMARY).grid(
                row=r, column=0, padx=16, pady=5, sticky="w"
            )
            ctk.CTkComboBox(
                section,
                values=values,
                variable=var,
                state="readonly",
                height=32,
                corner_radius=8,
                border_color=BORDER_INPUT,
                fg_color=BG_INPUT,
            ).grid(row=r, column=1, padx=16, pady=5, sticky="ew")

        # Sliders: Highlight Size, Highlight Opacity, Camera Zoom
        self.lbl_highlight_size = self._add_slider_row(
            section, 9, "Highlight Size", self.var_highlight_size, 1.0, 5.0, 40, f"{init_size:.1f}x", self._on_highlight_slider_change
        )
        self.lbl_hl_opacity = self._add_slider_row(
            section, 10, "Highlight Opacity", self.var_hl_opacity, 0.0, 1.0, 20, f"{init_opacity:.2f}", self._on_opacity_slider_change
        )
        self.lbl_zoom = self._add_slider_row(
            section, 11, "Camera Zoom", self.var_zoom, 1.5, 8.0, 26, f"{init_zoom:.1f}x", self._on_zoom_slider_change, pady=(5, 14)
        )

    def _add_slider_row(
        self,
        section: ctk.CTkFrame,
        row: int,
        label: str,
        var: ctk.DoubleVar,
        from_: float,
        to: float,
        steps: int,
        initial_text: str,
        command,
        pady=(5, 5),
    ) -> ctk.CTkLabel:
        ctk.CTkLabel(section, text=label, font=ctk.CTkFont(size=13), text_color=TEXT_PRIMARY).grid(
            row=row, column=0, padx=16, pady=pady, sticky="w"
        )
        frame = ctk.CTkFrame(section, fg_color="transparent")
        frame.grid(row=row, column=1, padx=16, pady=pady, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)

        val_lbl = ctk.CTkLabel(frame, text=initial_text, width=48, font=ctk.CTkFont(size=12, weight="bold"))
        val_lbl.grid(row=0, column=1, padx=(8, 0))

        ctk.CTkSlider(
            frame,
            from_=from_,
            to=to,
            number_of_steps=steps,
            variable=var,
            command=command,
            progress_color="#3b82f6",
            button_color="#3b82f6",
        ).grid(row=0, column=0, sticky="ew")
        return val_lbl

    def _apply_style_preset(self, preset_name: str) -> None:
        if preset_name == "Custom":
            return
        try:
            preset = get_preset(preset_name)
        except ValueError:
            return
        self.var_dark.set(bool(preset.get("dark_theme", False)))
        self.var_bg_color.set(str(preset.get("bg_color", "")))
        self.var_text_color.set(str(preset.get("text_color", "")))
        self.var_hl_color.set(str(preset.get("highlight_color", "")))
        self.var_highlight.set(bool(preset.get("highlight", True)))
        if preset.get("highlight_opacity") is not None:
            op = float(preset["highlight_opacity"])
            self.var_hl_opacity.set(op)
            self.lbl_hl_opacity.configure(text=f"{op:.2f}")
        self.var_blur_type.set(str(preset.get("blur_type", "None")))
        self.var_blur_intensity.set(str(preset.get("blur_intensity", "Low")))
        self.var_paper.set(bool(preset.get("paper", False)))
        self.var_chromatic.set(bool(preset.get("chromatic", False)))
        self._on_visual_setting_changed()

    def _on_visual_setting_changed(self, *_args) -> None:
        self._update_contrast_indicator()
        self._trigger_preview_update()

    def _update_contrast_indicator(self) -> None:
        if not hasattr(self, "lbl_contrast"):
            return
        try:
            report = evaluate_contrast(self.get_settings())
            grade = "AAA" if report["wcag_aaa"] else ("AA" if report["wcag_aa"] else "Low")
            color = "#10b981" if report["wcag_aa"] else "#f59e0b"
            self.lbl_contrast.configure(text=f"Contrast {report['ratio']:.1f}:1 ({grade})", text_color=color)
        except Exception:
            self.lbl_contrast.configure(text="Contrast: invalid color", text_color="#ef4444")

    def _build_speed_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            section,
            text="Timing, Motion & Export Format",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        init_wps = self._clamp_float(self.config_manager.get("default_wps", 1.5), 0.5, 50.0, 1.5)
        self.var_wps = ctk.DoubleVar(value=init_wps)
        self.var_wps_text = ctk.StringVar(value=f"{init_wps:.1f}")

        row_frame = ctk.CTkFrame(section, fg_color="transparent")
        row_frame.grid(row=1, column=0, padx=16, pady=(0, 6), sticky="ew")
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

        self.lbl_photo_warning = ctk.CTkLabel(
            section,
            text="",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_WARN,
            anchor="w",
        )
        self.lbl_photo_warning.grid(row=2, column=0, padx=16, pady=(0, 6), sticky="ew")

        grid_opts = ctk.CTkFrame(section, fg_color="transparent")
        grid_opts.grid(row=3, column=0, padx=16, pady=(0, 14), sticky="ew")
        for c in range(3):
            grid_opts.grid_columnconfigure(c, weight=1)

        self.var_transition = ctk.StringVar(value=str(self.config_manager.get("default_transition", "cut")))
        self.var_output_format = ctk.StringVar(value=str(self.config_manager.get("default_output_format", "mp4")))
        self.var_subtitles = ctk.StringVar(value=str(self.config_manager.get("default_subtitles_format", "none")))
        self.var_hold_first = ctk.StringVar(value=str(self.config_manager.get("default_hold_first", "")))
        self.var_hold_last = ctk.StringVar(value=str(self.config_manager.get("default_hold_last", "")))

        for col, (lbl, vals, var) in enumerate(
            [
                ("Transition", ["cut", "crossfade", "ken-burns"], self.var_transition),
                ("Format", ["mp4", "gif", "webm"], self.var_output_format),
                ("Subtitles", ["none", "srt", "vtt"], self.var_subtitles),
            ]
        ):
            ctk.CTkLabel(grid_opts, text=lbl, font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).grid(
                row=0, column=col, sticky="w", padx=(0 if col == 0 else 6, 0)
            )
            ctk.CTkComboBox(
                grid_opts,
                values=vals,
                variable=var,
                state="readonly",
                height=30,
                corner_radius=8,
                border_color=BORDER_INPUT,
                fg_color=BG_INPUT,
            ).grid(row=1, column=col, sticky="ew", padx=(0 if col == 0 else 6, 0), pady=(2, 8))

        ctk.CTkLabel(grid_opts, text="Hold First (s)", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).grid(
            row=2, column=0, sticky="w"
        )
        ctk.CTkEntry(
            grid_opts, textvariable=self.var_hold_first, placeholder_text="e.g. 1.2", height=30, fg_color=BG_INPUT
        ).grid(row=3, column=0, sticky="ew")

        ctk.CTkLabel(grid_opts, text="Hold Last (s)", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).grid(
            row=2, column=1, sticky="w", padx=(6, 0)
        )
        ctk.CTkEntry(
            grid_opts, textvariable=self.var_hold_last, placeholder_text="e.g. 1.5", height=30, fg_color=BG_INPUT
        ).grid(row=3, column=1, sticky="ew", padx=(6, 0))

    def _update_photosensitive_warning(self) -> None:
        if not hasattr(self, "lbl_photo_warning"):
            return
        warn = check_photosensitive_warning(self._get_wps())
        self.lbl_photo_warning.configure(text=warn or "")

    def _build_audio_section(self, row: int) -> None:
        section = self._make_section(row)

        ctk.CTkLabel(
            section,
            text="Transition Audio (Optional)",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=16, pady=(12, 8), sticky="w")

        audio_row = ctk.CTkFrame(section, fg_color="transparent")
        audio_row.grid(row=1, column=0, padx=16, pady=(0, 6), sticky="ew")
        audio_row.grid_columnconfigure(0, weight=1)

        self.entry_audio = ctk.CTkEntry(
            audio_row,
            placeholder_text="Select audio file (.mp3, .wav, .aac)...",
            height=34,
            corner_radius=8,
            border_color=BORDER_INPUT,
            fg_color=BG_INPUT,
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
            text="Played at each frame transition in MP4/WebM exports",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        ).grid(row=2, column=0, padx=16, pady=(0, 12), sticky="w")

    def _build_actions_section(self, row: int) -> None:
        section = self._make_section(row)
        section.grid_columnconfigure(0, weight=1)
        section.grid_columnconfigure(1, weight=1)

        self.btn_preview = ctk.CTkButton(
            section,
            text="Open Live Preview (Ctrl+P)",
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
            text="Export Animation (Ctrl+E)",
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
            text_color=TEXT_MUTED,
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

    def _on_opacity_slider_change(self, value: float) -> None:
        self.lbl_hl_opacity.configure(text=f"{float(value):.2f}")
        self._trigger_preview_update()

    def _on_zoom_slider_change(self, value: float) -> None:
        self.lbl_zoom.configure(text=f"{float(value):.1f}x")
        self._trigger_preview_update()

    def _on_wps_slider_change(self, value: float) -> None:
        self.var_wps_text.set(f"{float(value):.1f}")
        self._update_photosensitive_warning()

    def _sync_wps_from_entry(self) -> float:
        val = self._clamp_float(self.var_wps_text.get(), 0.5, 50.0, 1.5)
        self.var_wps.set(min(val, 20.0))
        self.var_wps_text.set(f"{val:g}")
        self._update_photosensitive_warning()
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
            self._refresh_file_list_ui()

    def select_pdfs(self) -> None:
        files = filedialog.askopenfilenames(filetypes=[("PDF Files", "*.pdf")])
        if not files:
            return

        self.pdf_files = list(files)
        self.selected_match_indices = None
        for pdf_file in self.pdf_files:
            self.config_manager.add_recent_pdf(pdf_file)

        self._last_settings_hash = None
        self._refresh_file_list_ui()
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

    @staticmethod
    def _parse_optional_color(raw: str) -> Optional[Tuple[int, int, int]]:
        val = raw.strip()
        if not val:
            return None
        rgb, _ = parse_color(val)
        return rgb

    def get_settings(self) -> dict:
        bg_rgb = None
        text_rgb = None
        hl_rgb = None
        try:
            bg_rgb = self._parse_optional_color(self.var_bg_color.get())
        except ValueError:
            pass
        try:
            text_rgb = self._parse_optional_color(self.var_text_color.get())
        except ValueError:
            pass
        try:
            hl_rgb = self._parse_optional_color(self.var_hl_color.get())
        except ValueError:
            pass

        return {
            "dark_theme": bool(self.var_dark.get()),
            "bg_color": bg_rgb,
            "text_color": text_rgb,
            "highlight": bool(self.var_highlight.get()),
            "highlight_color": hl_rgb,
            "highlight_opacity": round(float(self.var_hl_opacity.get()), 2),
            "chromatic": bool(self.var_chromatic.get()),
            "paper": bool(self.var_paper.get()),
            "show_citation": bool(self.var_citation.get()),
            "orientation": self.var_orientation.get(),
            "blur_type": self.var_blur_type.get(),
            "blur_intensity": self.var_blur_intensity.get(),
            "size_multiplier": round(float(self.var_highlight_size.get()), 2),
            "zoom": round(float(self.var_zoom.get()), 2),
        }

    def update_status(self, msg: str) -> None:
        if not self._is_closing:
            self.lbl_status.configure(text=msg)

    def _open_preview_window(self) -> None:
        if self.preview_window and self.preview_window.winfo_exists():
            self.preview_window.lift()
            return

        self.preview_window = ctk.CTkToplevel(self.root)
        self.preview_window.title("Live Preview — Space: Play/Pause · ←/→: Step · Esc: Close")
        self.preview_window.geometry("680x500")
        self.preview_window.minsize(340, 260)

        main_x = self.root.winfo_x()
        main_y = self.root.winfo_y()
        main_w = self.root.winfo_width()
        self.preview_window.geometry(f"+{main_x + main_w + 16}+{main_y}")

        canvas_frame = ctk.CTkFrame(self.preview_window, fg_color="#111115")
        canvas_frame.pack(expand=True, fill="both", padx=10, pady=(10, 6))

        self.preview_canvas_label = ctk.CTkLabel(
            canvas_frame,
            text="Select PDFs and enter search text to preview",
            text_color="#9ca3af",
        )
        self.preview_canvas_label.pack(expand=True, fill="both")

        bar = ctk.CTkFrame(self.preview_window, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkButton(bar, text="← Prev", width=72, command=lambda: self._step_preview(-1)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="Play / Pause", width=100, command=self._toggle_preview_playback).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="Next →", width=72, command=lambda: self._step_preview(1)).pack(side="left")
        self.preview_status_label = ctk.CTkLabel(bar, text="0 / 0", text_color=TEXT_MUTED)
        self.preview_status_label.pack(side="right")

        self.preview_window.protocol("WM_DELETE_WINDOW", self._on_preview_window_close)
        self.preview_window.bind("<Configure>", self._on_preview_resize)
        self.preview_window.bind("<space>", lambda _e: self._toggle_preview_playback())
        self.preview_window.bind("<Left>", lambda _e: self._step_preview(-1))
        self.preview_window.bind("<Right>", lambda _e: self._step_preview(1))
        self.preview_window.bind("<Escape>", lambda _e: self._on_preview_window_close())

        self._last_settings_hash = None
        self._schedule_preview_update()

    def _toggle_preview_playback(self) -> None:
        if not self.preview_frames:
            return
        if self.preview_running:
            self.preview_running = False
            if self._playback_after_id is not None and self.preview_window and self.preview_window.winfo_exists():
                try:
                    self.preview_window.after_cancel(self._playback_after_id)
                except Exception:
                    pass
                self._playback_after_id = None
        else:
            self.preview_running = True
            self._play_next_frame()

    def _step_preview(self, delta: int) -> None:
        if not self.preview_frames or not self.preview_window or not self.preview_window.winfo_exists():
            return
        self.preview_running = False
        if self._playback_after_id is not None:
            try:
                self.preview_window.after_cancel(self._playback_after_id)
            except Exception:
                pass
            self._playback_after_id = None
        current_size = (self.preview_window.winfo_width(), self.preview_window.winfo_height())
        if not self._preview_tk_frames or current_size != self._last_preview_size:
            self._resize_preview_frames(current_size)
        if self._preview_tk_frames and self.preview_canvas_label:
            self.current_frame_idx = (self.current_frame_idx + delta) % len(self._preview_tk_frames)
            tk_img = self._preview_tk_frames[self.current_frame_idx]
            self.preview_canvas_label.configure(image=tk_img, text="")
            self.preview_canvas_label.image = tk_img
            if self.preview_status_label:
                self.preview_status_label.configure(
                    text=f"{self.current_frame_idx + 1} / {len(self._preview_tk_frames)} (paused)"
                )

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
        self.preview_status_label = None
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
        match_flags = (
            bool(self.var_whole_word.get()),
            bool(self.var_case_sensitive.get()),
            bool(self.var_regex.get()),
            tuple(self.selected_match_indices) if self.selected_match_indices is not None else None,
        )
        payload = f"{text}|{sorted(settings.items())}|{self.pdf_files[:1]}|{match_flags}"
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
                    frame_indices=self.selected_match_indices,
                    whole_word=bool(self.var_whole_word.get()),
                    case_sensitive=bool(self.var_case_sensitive.get()),
                    regex=bool(self.var_regex.get()),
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
            if self.preview_status_label:
                self.preview_status_label.configure(text=f"{idx + 1} / {len(self._preview_tk_frames)}")
            self.current_frame_idx = (idx + 1) % len(self._preview_tk_frames)

        delay_ms = max(20, int((1.0 / self._get_wps()) * 1000))
        self._playback_after_id = self.preview_window.after(delay_ms, self._play_next_frame)

    def _resize_preview_frames(self, win_size: Tuple[int, int]) -> None:
        if not self.preview_frames:
            return

        avail_w = max(240, win_size[0] - 32)
        avail_h = max(180, win_size[1] - 72)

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
                "default_zoom": float(self.var_zoom.get()),
                "default_bg_color": self.var_bg_color.get(),
                "default_text_color": self.var_text_color.get(),
                "default_highlight_color": self.var_hl_color.get(),
                "default_highlight_opacity": float(self.var_hl_opacity.get()),
                "default_show_citation": bool(self.var_citation.get()),
                "default_transition": self.var_transition.get(),
                "default_output_format": self.var_output_format.get(),
                "default_subtitles_format": self.var_subtitles.get(),
                "default_hold_first": self.var_hold_first.get(),
                "default_hold_last": self.var_hold_last.get(),
                "default_whole_word": bool(self.var_whole_word.get()),
                "default_case_sensitive": bool(self.var_case_sensitive.get()),
                "default_regex": bool(self.var_regex.get()),
                "appearance_mode": self.var_appearance.get(),
                "ui_scale": self.var_ui_scale.get(),
                "window_geometry": self.root.geometry(),
            }
        )

    @staticmethod
    def _parse_optional_positive_float(raw: str) -> Optional[float]:
        s = raw.strip()
        if not s:
            return None
        val = float(s)
        return val if val > 0 else None

    def save_to_file(self) -> None:
        if not self.pdf_files:
            messagebox.showwarning("No PDFs", "Please select at least one PDF file first.")
            return

        search_text = self.entry_text.get().strip()
        if not search_text:
            messagebox.showwarning("No Search Text", "Please enter text to find and highlight.")
            return

        fmt = self.var_output_format.get().lower()
        filetypes_map = {
            "mp4": [("MP4 Video", "*.mp4")],
            "gif": [("Animated GIF", "*.gif")],
            "webm": [("WebM Video", "*.webm")],
        }
        output_file = filedialog.asksaveasfilename(
            defaultextension=f".{fmt}",
            filetypes=filetypes_map.get(fmt, [("MP4 Video", "*.mp4")]),
        )
        if not output_file:
            return

        pdf_paths = list(self.pdf_files)
        settings = self.get_settings()
        settings["preview_mode"] = False
        audio_file = self.entry_audio.get().strip() or None
        wps = self._get_wps()
        transition = self.var_transition.get()
        subtitles_fmt = self.var_subtitles.get().lower()
        hold_first = self._parse_optional_positive_float(self.var_hold_first.get())
        hold_last = self._parse_optional_positive_float(self.var_hold_last.get())
        match_opts = {
            "whole_word": bool(self.var_whole_word.get()),
            "case_sensitive": bool(self.var_case_sensitive.get()),
            "regex": bool(self.var_regex.get()),
            "frame_indices": list(self.selected_match_indices) if self.selected_match_indices is not None else None,
        }

        self.btn_save.configure(state="disabled")
        self.btn_preview.configure(state="disabled")
        self.update_status("Rendering full-resolution frames...")

        threading.Thread(
            target=self._render_video_worker,
            args=(pdf_paths, search_text, settings, output_file, audio_file, wps, fmt, transition, subtitles_fmt, hold_first, hold_last, match_opts),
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
        output_format: str,
        transition: str,
        subtitles_fmt: str,
        hold_first: Optional[float],
        hold_last: Optional[float],
        match_opts: dict,
    ) -> None:
        try:
            records = []
            frames = []
            for rec, img in self.pdf_processor.iter_frames(
                pdf_paths,
                search_text,
                settings,
                progress_callback=lambda msg: self.root.after(0, lambda m=msg: self.update_status(m)),
                frame_indices=match_opts["frame_indices"],
                whole_word=match_opts["whole_word"],
                case_sensitive=match_opts["case_sensitive"],
                regex=match_opts["regex"],
                context_chars=120 if subtitles_fmt in ("srt", "vtt") else 0,
            ):
                records.append(rec)
                frames.append(img)

            if not frames:
                self.root.after(0, lambda: messagebox.showwarning("No Matches", "No occurrences of the text were found."))
                return

            durations = [1.0 / wps] * len(frames)
            if hold_first is not None:
                durations[0] = hold_first
            if hold_last is not None:
                durations[-1] = hold_last

            self.root.after(
                0, lambda n=len(frames), f=output_format.upper(): self.update_status(f"Encoding {n} frames to {f}...")
            )
            success = self.video_renderer.save_video(
                frames,
                output_path,
                audio_path=audio_path,
                wps=wps,
                durations=durations,
                output_format=output_format,
                transition=transition,
            )

            if success:
                sub_msg = ""
                if subtitles_fmt in ("srt", "vtt"):
                    sub_path = write_subtitles(Path(output_path).with_suffix(f".{subtitles_fmt}"), records, durations, fmt=subtitles_fmt)
                    sub_msg = f"\nSubtitles: {sub_path}"
                self.root.after(0, lambda: self.config_manager.add_recent_output(output_path))
                self.root.after(
                    0,
                    lambda s=sub_msg: messagebox.showinfo(
                        "Success", f"Saved to:\n{output_path}\nFormat: {output_format.upper()} · Speed: {wps} wps{s}"
                    ),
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
