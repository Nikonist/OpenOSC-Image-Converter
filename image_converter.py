#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OpenOSC Image Converter v1.0
Convert any image to a PNG accepted by Zoyi ZT-703S / ZT-706S OpenOSC
screenshot viewer (/openosc/SCREENSHOTS).

Device requirements (from OpenOSC firmware):
  - Exactly 320 x 240
  - 8-bit RGB (colour type 2, no alpha)
  - Non-interlaced
  - zlib windowBits=11 (2 KiB) — standard Pillow PNGs are rejected
"""

from __future__ import annotations

import json
import os
import struct
import sys
import zlib
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
    _HAS_TK = True
except ImportError:
    _HAS_TK = False
    tk = ttk = filedialog = messagebox = simpledialog = None

try:
    from PIL import Image, ImageEnhance, ImageOps, ImageFilter
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False
    Image = ImageEnhance = ImageOps = ImageFilter = None

try:
    from PIL import ImageTk
except ImportError:
    ImageTk = None

APP_NAME = "OpenOSC Image Converter"
APP_VERSION = "1.0"
TARGET_W, TARGET_H = 320, 240
BG_COLOR = (0, 0, 0)

IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp", ".ico",
}

# Remember last folders between runs
def _config_path() -> Path:
    base = Path.home() / ".openosc_image_converter"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        base = Path.cwd()
    return base / "settings.json"


def load_settings() -> dict:
    try:
        data = json.loads(_config_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_settings(data: dict) -> None:
    try:
        cur = load_settings()
        cur.update(data)
        _config_path().write_text(json.dumps(cur, indent=2), encoding="utf-8")
    except Exception:
        pass



def write_device_png(img, dst_path: str) -> None:
    """Write a 320x240 RGB PNG that OpenOSC's viewer can decode (zlib wbits=11)."""
    if img.size != (TARGET_W, TARGET_H) or img.mode != "RGB":
        raise ValueError("write_device_png expects a 320x240 RGB image")

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", TARGET_W, TARGET_H, 8, 2, 0, 0, 0)
    raw = bytearray()
    pixels = img.tobytes()
    stride = TARGET_W * 3
    for y in range(TARGET_H):
        raw.append(0)
        raw.extend(pixels[y * stride : (y + 1) * stride])

    compressor = zlib.compressobj(level=6, method=zlib.DEFLATED, wbits=11, memLevel=8)
    compressed = compressor.compress(bytes(raw)) + compressor.flush()

    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )
    with open(dst_path, "wb") as f:
        f.write(data)


def prepare_canvas(src_path: str, bg=BG_COLOR):
    """Load any image into a 320x240 RGB canvas (fit / centre rules)."""
    im = Image.open(src_path)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        base = Image.new("RGBA", im.size, bg + (255,))
        rgba = im.convert("RGBA")
        base = Image.alpha_composite(base, rgba)
        im = base.convert("RGB")
    else:
        im = im.convert("RGB")

    w, h = im.size
    canvas = Image.new("RGB", (TARGET_W, TARGET_H), bg)

    if w == TARGET_W and h == TARGET_H:
        canvas.paste(im, (0, 0))
    elif w <= TARGET_W and h <= TARGET_H:
        canvas.paste(im, ((TARGET_W - w) // 2, (TARGET_H - h) // 2))
    else:
        scale = min(TARGET_W / w, TARGET_H / h)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas.paste(resized, ((TARGET_W - nw) // 2, (TARGET_H - nh) // 2))
    return canvas


def apply_adjustments(
    base,
    *,
    brightness: float = 1.0,
    contrast: float = 1.0,
    sharpness: float = 1.0,
    grayscale: bool = False,
    invert: bool = False,
):
    """Apply preview/export adjustments. Factors: 1.0 = unchanged."""
    im = base.copy()
    if brightness != 1.0:
        im = ImageEnhance.Brightness(im).enhance(brightness)
    if contrast != 1.0:
        im = ImageEnhance.Contrast(im).enhance(contrast)
    if sharpness != 1.0:
        im = ImageEnhance.Sharpness(im).enhance(sharpness)
    if grayscale:
        im = ImageOps.grayscale(im).convert("RGB")
    if invert:
        im = ImageOps.invert(im)
    return im


def convert_image(src_path: str, dst_path: str, bg=BG_COLOR):
    canvas = prepare_canvas(src_path, bg)
    write_device_png(canvas, dst_path)
    return canvas


def list_images(folder: str):
    names = []
    try:
        for name in os.listdir(folder):
            if Path(name).suffix.lower() in IMAGE_EXTENSIONS:
                full = os.path.join(folder, name)
                if os.path.isfile(full):
                    names.append(name)
    except OSError:
        return []
    names.sort(key=str.lower)
    return names


class ConverterApp(tk.Tk if _HAS_TK else object):
    def __init__(self):
        if not _HAS_TK:
            raise RuntimeError("tkinter is required for the GUI")
        super().__init__()
        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.configure(bg="#1e1e2e")

        # Wide enough for the full toolbar (Open / Convert / checkbox / all adjust buttons)
        # plus the 320x240 preview at 2x (640x480) and the left file list.
        left_w = 300
        preview_w, preview_h = TARGET_W * 2, TARGET_H * 2  # 640 x 480
        pad_x, pad_y = 120, 180  # toolbar, status, labels, padding
        win_w = left_w + preview_w + pad_x + 80  # ~1140
        win_h = preview_h + pad_y
        self.minsize(1100, win_h - 60)

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        win_w = min(max(win_w, 1140), sw - 40)
        win_h = min(win_h, sh - 80)
        self.geometry(f"{win_w}x{win_h}+{(sw - win_w) // 2}+{(sh - win_h) // 2}")

        settings = load_settings()
        self._last_open_dir = settings.get("last_open_dir") or None
        self._last_save_dir = settings.get("last_save_dir") or None
        if self._last_open_dir and not os.path.isdir(self._last_open_dir):
            self._last_open_dir = None
        if self._last_save_dir and not os.path.isdir(self._last_save_dir):
            self._last_save_dir = None

        self._folder = None
        self._files = []
        self._selected = None
        self._base_canvas = None  # 320x240 before adjustments
        self._photo = None
        self._src_size = None

        # Adjustment state (global when "Keep adjustments for all images" is on)
        self._brightness = 1.0
        self._contrast = 1.0
        self._sharpness = 1.0
        self._grayscale = False
        self._invert = False
        self._apply_all = bool(settings.get("apply_adjustments_to_all", False))
        # Per-image adjustments used when the checkbox is OFF
        # key = filename, value = dict(brightness, contrast, sharpness, grayscale, invert)
        self._per_image_adj: dict = {}
        self._loading = False
        self._loading_after = None
        self._loading_msg = ""
        self._loading_step = 0

        self._build_style()
        self._build_ui()

    def _build_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        bg, panel, text, accent, muted, border = (
            "#1e1e2e",
            "#181825",
            "#cdd6f4",
            "#89b4fa",
            "#6c7086",
            "#313244",
        )
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=text)
        style.configure("Muted.TLabel", background=bg, foreground=muted)
        style.configure("TLabelframe", background=bg, foreground=accent)
        style.configure("TLabelframe.Label", background=bg, foreground=accent)
        style.configure("Vertical.TScrollbar", background=border, troughcolor=panel)
        style.configure(
            "Horizontal.TScale",
            background=bg,
            troughcolor=border,
            bordercolor=border,
            lightcolor=accent,
            darkcolor=border,
        )

    def _dark_button(self, parent, text, command, *, primary=False):
        """Classic tk.Button so colours are not overridden by ttk themes.

        Normal: slightly lighter dark grey + white label (visible on window bg)
        primary (Convert): dark red + white bold label
        """
        if primary:
            bg = "#8B1515"
            active = "#A61E1E"
            font = ("Segoe UI", 10, "bold")
        else:
            # Lighter than window (#1e1e2e) so buttons stand out
            bg = "#3A3A4A"
            active = "#4E4E62"
            font = ("Segoe UI", 9, "normal")
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#FFFFFF",
            activebackground=active,
            activeforeground="#FFFFFF",
            disabledforeground="#AAAAAA",
            relief=tk.RAISED,
            bd=1,
            padx=14,
            pady=7,
            cursor="hand2",
            font=font,
            highlightthickness=0,
            highlightbackground=bg,
            highlightcolor=bg,
        )
        btn.configure(bg=bg, fg="#FFFFFF", activebackground=active, activeforeground="#FFFFFF")
        return btn

    def _set_adjust_label(self, btn, active: bool, base_text: str):
        """White label when inactive; bright green when effect is applied."""
        if active:
            btn.configure(text=base_text, fg="#39FF14", activeforeground="#39FF14")
        else:
            btn.configure(text=base_text, fg="#FFFFFF", activeforeground="#FFFFFF")

    def _build_ui(self):
        # --- Top toolbar (tk.Frame so button colours are reliable) ---
        top = tk.Frame(self, bg="#1e1e2e")
        top.pack(fill=tk.X, padx=12, pady=(12, 8))

        self._dark_button(top, "Open folder…", self._on_open_folder).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        self._dark_button(top, "Convert current", self._on_convert_current, primary=True).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self._dark_button(top, "Convert all", self._on_convert_all).pack(
            side=tk.LEFT, padx=(0, 12)
        )

        self._apply_all_var = tk.BooleanVar(value=self._apply_all)
        self._apply_all_cb = tk.Checkbutton(
            top,
            text="Keep adjustments for all images",
            variable=self._apply_all_var,
            command=self._on_apply_all_toggle,
            bg="#1e1e2e",
            fg="#cdd6f4",
            activebackground="#1e1e2e",
            activeforeground="#cdd6f4",
            selectcolor="#3A3A4A",
            highlightthickness=0,
            font=("Segoe UI", 9),
        )
        self._apply_all_cb.pack(side=tk.LEFT, padx=(4, 8))

        # Adjustments on the top-right
        adj = tk.Frame(top, bg="#1e1e2e")
        adj.pack(side=tk.RIGHT)

        self._sharp_btn = self._dark_button(adj, "Sharpness…", self._on_sharpness)
        self._sharp_btn.pack(side=tk.LEFT, padx=2)
        self._bc_btn = self._dark_button(adj, "Brightness / Contrast…", self._on_brightness_contrast)
        self._bc_btn.pack(side=tk.LEFT, padx=2)
        self._bw_btn = self._dark_button(adj, "B&W", self._on_toggle_bw)
        self._bw_btn.pack(side=tk.LEFT, padx=2)
        self._inv_btn = self._dark_button(adj, "Invert", self._on_toggle_invert)
        self._inv_btn.pack(side=tk.LEFT, padx=2)
        self._dark_button(adj, "Reset", self._on_reset_adjustments).pack(side=tk.LEFT, padx=(8, 2))
        self._dark_button(adj, "About", self._on_about).pack(side=tk.LEFT, padx=(8, 0))

        # --- Main split ---
        body = ttk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 4))

        left = ttk.Frame(body, width=280)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left.pack_propagate(False)

        ttk.Label(left, text="Source folder").pack(anchor=tk.W)
        self.folder_var = tk.StringVar(value="(no folder selected)")
        ttk.Label(
            left, textvariable=self.folder_var, style="Muted.TLabel", wraplength=260
        ).pack(anchor=tk.W, pady=(2, 8))

        list_fr = ttk.LabelFrame(left, text="Images")
        list_fr.pack(fill=tk.BOTH, expand=True)

        list_inner = ttk.Frame(list_fr)
        list_inner.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        self.listbox = tk.Listbox(
            list_inner,
            bg="#181825",
            fg="#cdd6f4",
            selectbackground="#313244",
            selectforeground="#89b4fa",
            activestyle="none",
            highlightthickness=0,
            borderwidth=0,
            font=("Segoe UI", 10),
            exportselection=False,
        )
        scroll = ttk.Scrollbar(list_inner, orient=tk.VERTICAL, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select_file)
        self.listbox.bind("<Double-Button-1>", lambda e: self._on_convert_current())

        right = ttk.LabelFrame(body, text="Preview (320×240 device)")
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.preview = tk.Label(right, bg="#000000", bd=0)
        self.preview.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        bottom = ttk.Frame(self)
        bottom.pack(fill=tk.X, padx=12, pady=(4, 8))

        self.status = tk.StringVar(value="Open a folder (pick any image inside it to see files)")
        ttk.Label(bottom, textvariable=self.status, style="Muted.TLabel").pack(
            side=tk.LEFT, anchor=tk.W
        )
        tk.Label(
            bottom,
            text="By Nikonist",
            bg="#1e1e2e",
            fg="#ffffff",
            font=("Segoe UI", 7),
        ).pack(side=tk.RIGHT, anchor=tk.E)

    # ----- folder / list -----

    def _start_loading(self, message: str = "Loading"):
        """Animated loading indicator in the preview panel + status text."""
        self._loading = True
        self._loading_msg = message
        self._loading_step = 0
        self.status.set(message + "…")
        # Clear previous photo so text/animation is visible
        self._photo = None
        self.preview.configure(image="", text="")
        self.update_idletasks()
        self._animate_loading()

    def _animate_loading(self):
        if not getattr(self, "_loading", False):
            return
        # Braille-style spinner + message in the preview area
        frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        spin = frames[self._loading_step % len(frames)]
        dots = "." * ((self._loading_step % 3) + 1)
        label = f"{spin}  {self._loading_msg}{dots}"
        self.status.set(f"{self._loading_msg}{dots}")
        # Draw spinner frame into preview with PIL so it is large and clear
        try:
            canvas = Image.new("RGB", (TARGET_W * 2, TARGET_H * 2), (30, 30, 46))
            from PIL import ImageDraw, ImageFont
            draw = ImageDraw.Draw(canvas)
            # Try a readable font size
            font_large = None
            for name in (
                "C:/Windows/Fonts/segoeui.ttf",
                "C:/Windows/Fonts/arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ):
                try:
                    if os.path.isfile(name):
                        font_large = ImageFont.truetype(name, 28)
                        break
                except Exception:
                    pass
            if font_large is None:
                font_large = ImageFont.load_default()
            text = f"{spin}  Loading images{dots}"
            # Centre text
            try:
                bbox = draw.textbbox((0, 0), text, font=font_large)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            except Exception:
                tw, th = len(text) * 10, 20
            x = (canvas.width - tw) // 2
            y = (canvas.height - th) // 2
            draw.text((x, y), text, fill=(137, 180, 250), font=font_large)
            sub = self._loading_msg
            try:
                bbox2 = draw.textbbox((0, 0), sub, font=font_large)
                tw2 = bbox2[2] - bbox2[0]
            except Exception:
                tw2 = len(sub) * 8
            draw.text(
                ((canvas.width - tw2) // 2, y + th + 16),
                sub,
                fill=(108, 112, 134),
                font=font_large,
            )
            if ImageTk is not None:
                self._photo = ImageTk.PhotoImage(canvas)
                self.preview.configure(image=self._photo, text="")
        except Exception:
            self.preview.configure(
                image="",
                text=label,
                fg="#89b4fa",
                bg="#1e1e2e",
                font=("Segoe UI", 14),
            )
        self._loading_step += 1
        self._loading_after = self.after(90, self._animate_loading)

    def _stop_loading(self):
        self._loading = False
        if getattr(self, "_loading_after", None):
            try:
                self.after_cancel(self._loading_after)
            except Exception:
                pass
            self._loading_after = None

    def _on_open_folder(self):
        """Open a file dialog that shows image files, then load that file's folder.

        Native folder dialogs only list directories, so users cannot see whether
        images are present. Picking any image reveals files and loads its folder.
        """
        path = filedialog.askopenfilename(
            title="Select any image in the folder you want to open",
            initialdir=self._last_open_dir or self._folder or None,
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp *.ico"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        folder = os.path.dirname(path)
        picked = os.path.basename(path)
        self._last_open_dir = folder
        save_settings({"last_open_dir": folder})
        self._load_folder(folder, select_name=picked)

    def _load_folder(self, folder: str, select_name: str | None = None):
        self._start_loading("Scanning folder")
        self.folder_var.set(folder)
        self.listbox.delete(0, tk.END)
        self.preview.configure(image="", text="Loading…")
        self._photo = None
        self.update_idletasks()

        self._folder = folder
        # Yield to UI so the spinner is visible before the blocking scan
        self.update()
        self._files = list_images(folder)
        self.update()

        self._start_loading(f"Loading list (0/{len(self._files)})")
        self.update_idletasks()

        # Fill list in small batches so the window stays responsive
        batch = 40
        total = len(self._files)
        for i, name in enumerate(self._files):
            self.listbox.insert(tk.END, name)
            if i % batch == 0:
                self._loading_msg = f"Loading list ({i + 1}/{total})"
                # Process pending after() frames so the preview spinner moves
                self.update()

        self._selected = None
        self._base_canvas = None
        self._src_size = None
        self._per_image_adj.clear()
        self._on_reset_adjustments(silent=True)

        n = len(self._files)
        if not n:
            self._stop_loading()
            self.preview.configure(image="", text="")
            self.status.set("No images found in this folder")
            return

        index = 0
        if select_name and select_name in self._files:
            index = self._files.index(select_name)
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(index)
        self.listbox.activate(index)
        self.listbox.see(index)

        self._start_loading("Preparing preview")
        self.update_idletasks()
        self._on_select_file()
        self._stop_loading()
        self._update_status_line()

    def _get_current_adj(self) -> dict:
        """Snapshot of the current adjustment values."""
        return {
            "brightness": self._brightness,
            "contrast": self._contrast,
            "sharpness": self._sharpness,
            "grayscale": self._grayscale,
            "invert": self._invert,
        }

    def _set_current_adj(self, adj: dict | None) -> None:
        """Apply a stored adjustment dict (or defaults if None)."""
        if not adj:
            self._brightness = 1.0
            self._contrast = 1.0
            self._sharpness = 1.0
            self._grayscale = False
            self._invert = False
        else:
            self._brightness = float(adj.get("brightness", 1.0))
            self._contrast = float(adj.get("contrast", 1.0))
            self._sharpness = float(adj.get("sharpness", 1.0))
            self._grayscale = bool(adj.get("grayscale", False))
            self._invert = bool(adj.get("invert", False))

    def _save_adj_for(self, name: str | None) -> None:
        """Remember current adjustments for an image (only used when checkbox is off)."""
        if name and not self._apply_all_var.get():
            self._per_image_adj[name] = self._get_current_adj()

    def _on_select_file(self, event=None):
        if not self._folder:
            return
        sel = self.listbox.curselection()
        if not sel:
            return
        name = self._files[sel[0]]
        prev = self._selected

        # When not sharing adjustments across images, remember the previous image's settings
        if prev is not None and prev != name and not self._apply_all_var.get():
            self._save_adj_for(prev)

        self._selected = name
        path = os.path.join(self._folder, name)
        try:
            with Image.open(path) as im:
                self._src_size = im.size
            self._base_canvas = prepare_canvas(path)

            # Restore this image's remembered adjustments (or defaults) when checkbox is off
            if not self._apply_all_var.get() and prev is not None and prev != name:
                self._set_current_adj(self._per_image_adj.get(name))

            self._refresh_preview()
            self._update_status_line()
        except Exception as ex:
            self._base_canvas = None
            self.preview.configure(image="", text=f"Cannot preview\n{ex}")
            self._photo = None
            self.status.set(f"Error: {ex}")

    def _on_apply_all_toggle(self):
        self._apply_all = bool(self._apply_all_var.get())
        save_settings({"apply_adjustments_to_all": self._apply_all})
        # When turning the shared mode ON, keep current values as the global set.
        # When turning it OFF, store the current values for the active image so they
        # are not lost, and future switches will use per-image memory.
        if not self._apply_all and self._selected:
            self._save_adj_for(self._selected)

    def _current_image(self):
        if self._base_canvas is None:
            return None
        return apply_adjustments(
            self._base_canvas,
            brightness=self._brightness,
            contrast=self._contrast,
            sharpness=self._sharpness,
            grayscale=self._grayscale,
            invert=self._invert,
        )

    def _refresh_preview(self):
        im = self._current_image()
        if im is None or ImageTk is None:
            return
        show = im.resize((TARGET_W * 2, TARGET_H * 2), Image.Resampling.NEAREST)
        self._photo = ImageTk.PhotoImage(show)
        self.preview.configure(image=self._photo, text="")

    def _update_status_line(self):
        if not self._selected or not self._src_size:
            return
        w, h = self._src_size
        flags = []
        if self._grayscale:
            flags.append("B&W")
        if self._invert:
            flags.append("Invert")
        if self._brightness != 1.0:
            flags.append(f"B={self._brightness:.2f}")
        if self._contrast != 1.0:
            flags.append(f"C={self._contrast:.2f}")
        if self._sharpness != 1.0:
            flags.append(f"S={self._sharpness:.2f}")
        extra = (" · " + ", ".join(flags)) if flags else ""
        self.status.set(
            f"Selected: {self._selected}  ({w}×{h})  →  320×240 RGB PNG{extra}"
        )
        # Adjustment buttons: bright green label when effect is active
        self._set_adjust_label(
            self._sharp_btn,
            abs(self._sharpness - 1.0) > 0.01,
            "Sharpness…",
        )
        self._set_adjust_label(
            self._bc_btn,
            abs(self._brightness - 1.0) > 0.01 or abs(self._contrast - 1.0) > 0.01,
            "Brightness / Contrast…",
        )
        self._set_adjust_label(self._bw_btn, self._grayscale, "B&W")
        self._set_adjust_label(self._inv_btn, self._invert, "Invert")

    # ----- adjustments -----

    def _on_sharpness(self):
        if self._base_canvas is None:
            messagebox.showinfo("Sharpness", "Select an image first.")
            return
        dlg = tk.Toplevel(self)
        dlg.title("Sharpness")
        dlg.configure(bg="#1e1e2e")
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)

        s_var = tk.DoubleVar(value=self._sharpness)
        ttk.Label(dlg, text="Sharpness (1.0 = normal, higher = sharper)").pack(
            anchor=tk.W, padx=12, pady=(12, 4)
        )
        s_scale = ttk.Scale(
            dlg, from_=0.0, to=3.0, variable=s_var, orient=tk.HORIZONTAL, length=280
        )
        s_scale.pack(padx=12, fill=tk.X)
        s_lbl = ttk.Label(dlg, text=f"{s_var.get():.2f}")
        s_lbl.pack(anchor=tk.E, padx=12)

        def on_change(_=None):
            s_lbl.configure(text=f"{s_var.get():.2f}")
            self._sharpness = s_var.get()
            self._refresh_preview()
            self._update_status_line()

        s_scale.configure(command=on_change)

        def close():
            dlg.destroy()

        ok = tk.Button(
            dlg,
            text="OK",
            command=close,
            bg="#3A3A4A",
            fg="#FFFFFF",
            activebackground="#4E4E62",
            activeforeground="#FFFFFF",
            relief=tk.RAISED,
            bd=1,
            padx=16,
            pady=6,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        ok.configure(bg="#3A3A4A", fg="#FFFFFF")
        ok.pack(pady=12)
        dlg.wait_window()

    def _on_brightness_contrast(self):
        if self._base_canvas is None:
            messagebox.showinfo("Brightness / Contrast", "Select an image first.")
            return
        dlg = tk.Toplevel(self)
        dlg.title("Brightness / Contrast")
        dlg.configure(bg="#1e1e2e")
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)

        b_var = tk.DoubleVar(value=self._brightness)
        c_var = tk.DoubleVar(value=self._contrast)

        ttk.Label(dlg, text="Brightness (1.0 = normal)").pack(anchor=tk.W, padx=12, pady=(12, 4))
        b_scale = ttk.Scale(dlg, from_=0.2, to=2.5, variable=b_var, orient=tk.HORIZONTAL, length=280)
        b_scale.pack(padx=12, fill=tk.X)
        b_lbl = ttk.Label(dlg, text=f"{b_var.get():.2f}")
        b_lbl.pack(anchor=tk.E, padx=12)

        ttk.Label(dlg, text="Contrast (1.0 = normal)").pack(anchor=tk.W, padx=12, pady=(12, 4))
        c_scale = ttk.Scale(dlg, from_=0.2, to=2.5, variable=c_var, orient=tk.HORIZONTAL, length=280)
        c_scale.pack(padx=12, fill=tk.X)
        c_lbl = ttk.Label(dlg, text=f"{c_var.get():.2f}")
        c_lbl.pack(anchor=tk.E, padx=12)

        def on_change(_=None):
            b_lbl.configure(text=f"{b_var.get():.2f}")
            c_lbl.configure(text=f"{c_var.get():.2f}")
            self._brightness = b_var.get()
            self._contrast = c_var.get()
            self._refresh_preview()
            self._update_status_line()

        b_scale.configure(command=on_change)
        c_scale.configure(command=on_change)

        def close():
            dlg.destroy()

        ok = tk.Button(
            dlg,
            text="OK",
            command=close,
            bg="#3A3A4A",
            fg="#FFFFFF",
            activebackground="#4E4E62",
            activeforeground="#FFFFFF",
            relief=tk.RAISED,
            bd=1,
            padx=16,
            pady=6,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        ok.configure(bg="#3A3A4A", fg="#FFFFFF")
        ok.pack(pady=12)
        dlg.wait_window()

    def _on_toggle_bw(self):
        if self._base_canvas is None:
            messagebox.showinfo("B&W", "Select an image first.")
            return
        self._grayscale = not self._grayscale
        self._refresh_preview()
        self._update_status_line()

    def _on_toggle_invert(self):
        if self._base_canvas is None:
            messagebox.showinfo("Invert", "Select an image first.")
            return
        self._invert = not self._invert
        self._refresh_preview()
        self._update_status_line()

    def _on_reset_adjustments(self, silent: bool = False):
        self._brightness = 1.0
        self._contrast = 1.0
        self._sharpness = 1.0
        self._grayscale = False
        self._invert = False
        # Clear remembered adjustments for the current image (per-image mode)
        if self._selected and not self._apply_all_var.get():
            self._per_image_adj.pop(self._selected, None)
        if self._base_canvas is not None:
            self._refresh_preview()
            self._update_status_line()
        else:
            # Still restore white labels
            if hasattr(self, "_sharp_btn"):
                self._set_adjust_label(self._sharp_btn, False, "Sharpness…")
                self._set_adjust_label(self._bc_btn, False, "Brightness / Contrast…")
                self._set_adjust_label(self._bw_btn, False, "B&W")
                self._set_adjust_label(self._inv_btn, False, "Invert")
            if not silent:
                self.status.set("Adjustments reset")

    # ----- convert / about -----

    def _export_image(self, src_path: str, dst_path: str, use_current_adjustments: bool):
        """Build 320x240 canvas from source, apply active adjustments, write device PNG.

        Never modifies the original file — only the exported PNG.
        """
        canvas = prepare_canvas(src_path)
        if use_current_adjustments:
            canvas = apply_adjustments(
                canvas,
                brightness=self._brightness,
                contrast=self._contrast,
                sharpness=self._sharpness,
                grayscale=self._grayscale,
                invert=self._invert,
            )
        write_device_png(canvas, dst_path)
        return canvas

    def _on_convert_current(self):
        """Convert the selected image only, with all active effects applied to the export."""
        if not self._folder or not self._selected:
            messagebox.showinfo("Convert current", "Select a folder and an image first.")
            return
        # Prefer in-memory preview pipeline (same as on screen)
        im = self._current_image()
        if im is None:
            messagebox.showinfo("Convert current", "Select a folder and an image first.")
            return
        default_name = Path(self._selected).stem + ".png"
        initial_dir = self._last_save_dir or self._folder or self._last_open_dir
        path = filedialog.asksaveasfilename(
            title="Save device PNG (current image)",
            defaultextension=".png",
            initialfile=default_name,
            initialdir=initial_dir,
            filetypes=[("PNG", "*.png"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            write_device_png(im, path)
            save_dir = os.path.dirname(path)
            if save_dir:
                self._last_save_dir = save_dir
                save_settings({"last_save_dir": save_dir})
            self.status.set(f"Saved {path}")
            messagebox.showinfo(
                "Saved",
                f"Saved:\n{path}\n\nActive effects were applied to this export only\n"
                f"(original file was not modified).\n\n"
                f"Copy to /openosc/SCREENSHOTS/ on the device.",
            )
        except Exception as ex:
            messagebox.showerror("Save failed", str(ex))

    def _on_convert_all(self):
        """Convert every image in the list. Active effects are applied to each export."""
        if not self._folder or not self._files:
            messagebox.showinfo("Convert all", "Open a folder with images first.")
            return
        out_dir = filedialog.askdirectory(
            title="Choose folder for converted PNGs",
            initialdir=self._last_save_dir or self._folder or self._last_open_dir,
        )
        if not out_dir:
            return
        self._last_save_dir = out_dir
        save_settings({"last_save_dir": out_dir})

        total = len(self._files)
        ok = 0
        errors = []
        # Remember current selection state so we can restore the preview afterwards
        saved_adj = self._get_current_adj()
        share = self._apply_all_var.get()
        # If leaving the current image, store its adjustments first
        if self._selected and not share:
            self._save_adj_for(self._selected)

        self._start_loading(f"Converting 0/{total}")
        self.update()
        for i, name in enumerate(self._files):
            self._loading_msg = f"Converting {i + 1}/{total}"
            self.update()
            src = os.path.join(self._folder, name)
            dst = os.path.join(out_dir, Path(name).stem + ".png")
            try:
                if share:
                    # Shared mode: same adjustments for every image
                    self._export_image(src, dst, use_current_adjustments=True)
                else:
                    # Per-image mode: use each image's remembered adjustments
                    adj = self._per_image_adj.get(name)
                    self._set_current_adj(adj)
                    self._export_image(src, dst, use_current_adjustments=True)
                ok += 1
            except Exception as ex:
                errors.append(f"{name}: {ex}")
        # Restore the adjustments that were active for the selected image
        self._set_current_adj(saved_adj)
        self._stop_loading()
        # Restore preview for selection
        if self._selected:
            self._refresh_preview()
            self._update_status_line()
        else:
            self.status.set(f"Converted {ok}/{total}")

        msg = f"Converted {ok} of {total} image(s) to:\n{out_dir}\n\n"
        msg += "Active effects were applied to each export\n(original files were not modified)."
        if errors:
            msg += "\n\nErrors:\n" + "\n".join(errors[:8])
            if len(errors) > 8:
                msg += f"\n… and {len(errors) - 8} more"
            messagebox.showwarning("Convert all", msg)
        else:
            messagebox.showinfo("Convert all", msg)
        self.status.set(f"Converted {ok}/{total} → {out_dir}")

    def _on_about(self):
        messagebox.showinfo(
            "About",
            f"{APP_NAME} v{APP_VERSION}\n"
            "By Nikonist\n\n"
            "Converts any image to a PNG accepted by the\n"
            "OpenOSC screenshot viewer on ZT-703S / ZT-706S.\n\n"
            "Open folder: pick any image so you can see files;\n"
            "its folder is loaded into the list.\n\n"
            "Place the file in /openosc/SCREENSHOTS/ on the device.",
        )


def main():
    if not _HAS_PIL:
        print("Pillow is required: pip install Pillow")
        sys.exit(1)
    if len(sys.argv) >= 2 and not sys.argv[1].startswith("-"):
        src = sys.argv[1]
        dst = (
            sys.argv[2]
            if len(sys.argv) >= 3
            else str(Path(src).with_name(Path(src).stem + ".png"))
        )
        convert_image(src, dst)
        print(f"Wrote {dst}")
        return
    if not _HAS_TK:
        print("tkinter is required (included with the official Windows Python installer).")
        sys.exit(1)
    app = ConverterApp()
    app.mainloop()


if __name__ == "__main__":
    main()
