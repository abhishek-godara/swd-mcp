"""PIN-locked topmost black screen curtain covering all monitors.

Prevents desk users at college lab PCs from seeing or touching SolidWorks while
keeping Windows unlocked so pywinauto, COM automation, and screenshots continue
to work uninterrupted.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import tkinter as tk
from pathlib import Path

from _lab_common import KIT_DIR, ensure_logs_dir, load_env_file, verify_pin

LOCK_FLAG_PATH = ensure_logs_dir() / "curtain.lock"


def _get_virtual_screen_geometry() -> tuple[int, int, int, int]:
    """Return (x, y, width, height) spanning all connected monitors."""
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            # SM_XVIRTUALSCREEN=76, SM_YVIRTUALSCREEN=77, SM_CXVIRTUALSCREEN=78, SM_CYVIRTUALSCREEN=79
            x = int(user32.GetSystemMetrics(76))
            y = int(user32.GetSystemMetrics(77))
            w = int(user32.GetSystemMetrics(78))
            h = int(user32.GetSystemMetrics(79))
            if w > 0 and h > 0:
                return x, y, w, h
        except Exception:
            pass
    return 0, 0, 1920, 1080


class LabScreenCurtain:
    """Fullscreen topmost black overlay with PIN-protected unlock."""

    def __init__(self, pin_hash: str, auto_close_sec: float | None = None) -> None:
        self.pin_hash = pin_hash
        self.auto_close_sec = auto_close_sec
        self.root = tk.Tk()
        self.root.title("SW Lab Worker Curtain")
        self.root.configure(bg="black")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        x, y, w, h = _get_virtual_screen_geometry()
        self.root.geometry(f"{w}x{h}+{x}+{y}")

        self._status_var = tk.StringVar(
            value="REMOTE CAD SESSION ACTIVE — SCREEN LOCKED\nPress Ctrl+Alt+U or click to enter Admin PIN"
        )
        self._pin_var = tk.StringVar()
        self._prompt_visible = False

        self._center_frame = tk.Frame(self.root, bg="black")
        self._center_frame.place(relx=0.5, rely=0.5, anchor="center")

        self._label = tk.Label(
            self._center_frame,
            textvariable=self._status_var,
            fg="#555555",
            bg="black",
            font=("Segoe UI", 14),
            justify="center",
        )
        self._label.pack(pady=10)

        self._entry_frame = tk.Frame(self._center_frame, bg="black")
        self._pin_entry = tk.Entry(
            self._entry_frame,
            textvariable=self._pin_var,
            show="*",
            font=("Segoe UI", 16),
            width=16,
            justify="center",
            bg="#111111",
            fg="#ffffff",
            insertbackground="#ffffff",
        )
        self._pin_entry.pack(side="left", padx=6)
        self._unlock_btn = tk.Button(
            self._entry_frame,
            text="Unlock",
            command=self._attempt_unlock,
            bg="#222222",
            fg="#ffffff",
            font=("Segoe UI", 12),
        )
        self._unlock_btn.pack(side="left")

        self.root.bind("<Button-1>", self._show_pin_prompt)
        self.root.bind("<Control-Alt-u>", self._show_pin_prompt)
        self.root.bind("<Return>", lambda _e: self._attempt_unlock())
        # Prevent Alt+F4 from closing without PIN
        self.root.protocol("WM_DELETE_WINDOW", lambda: None)

    def _show_pin_prompt(self, _event=None) -> None:
        if not self._prompt_visible:
            self._prompt_visible = True
            self._entry_frame.pack(pady=8)
        self._pin_entry.focus_set()

    def _attempt_unlock(self) -> None:
        pin = self._pin_var.get().strip()
        if verify_pin(pin, self.pin_hash):
            self._cleanup_and_exit()
        else:
            self._pin_var.set("")
            self._status_var.set("Invalid PIN — Screen remains locked")

    def _poll_lock_flag(self) -> None:
        # Allow remote control_plane_agent to unlock by removing curtain.lock
        if not LOCK_FLAG_PATH.exists():
            self._cleanup_and_exit()
            return
        self.root.attributes("-topmost", True)
        self.root.after(500, self._poll_lock_flag)

    def _cleanup_and_exit(self) -> None:
        try:
            LOCK_FLAG_PATH.unlink(missing_ok=True)
        except Exception:
            pass
        self.root.quit()
        self.root.destroy()

    def run(self) -> None:
        LOCK_FLAG_PATH.write_text(str(os.getpid()), encoding="utf-8")
        self.root.after(500, self._poll_lock_flag)
        if self.auto_close_sec is not None and self.auto_close_sec > 0:
            self.root.after(int(self.auto_close_sec * 1000), self._cleanup_and_exit)
        self.root.mainloop()


def main() -> int:
    load_env_file(KIT_DIR / ".env")
    parser = argparse.ArgumentParser(description="PIN-locked Lab Screen Curtain")
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Optional auto-close duration in seconds (for testing)",
    )
    parser.add_argument(
        "--unlock",
        action="store_true",
        help="Remove curtain.lock to dismiss an active curtain",
    )
    args = parser.parse_args()

    if args.unlock:
        LOCK_FLAG_PATH.unlink(missing_ok=True)
        return 0

    pin_hash = os.environ.get("CURTAIN_PIN_HASH", "").strip()
    if not pin_hash:
        # Fallback dev PIN hash for "0000" only if .env is not yet generated
        import hashlib

        pin_hash = "sha256$" + hashlib.sha256(b"0000").hexdigest()

    curtain = LabScreenCurtain(pin_hash=pin_hash, auto_close_sec=args.duration)
    curtain.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
