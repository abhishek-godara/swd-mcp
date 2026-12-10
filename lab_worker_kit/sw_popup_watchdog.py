"""SolidWorks Win32 (#32770) popup & modal dialog watchdog.

Polls every 1.5s for popup dialogs owned by SLDWORKS.exe, auto-dismisses safe
allowlist dialogs via pywinauto/UIA, captures unknown dialogs + cropped JPEG
to logs/watchdog_alert.json without blind clicking, and exposes:
  - sw_check_popups()
  - sw_click_popup(button_name)
  - sw_apply_silent_com_defaults()
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _lab_common import ensure_logs_dir

logger = logging.getLogger("sw_popup_watchdog")

POLL_INTERVAL_SEC = 1.5
ALERT_LOG_PATH = ensure_logs_dir() / "watchdog_alert.json"

# Safe allowlist rules: (rule_name, title_or_body_keywords, preferred_buttons)
SAFE_DIALOG_ALLOWLIST: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    (
        "resource_monitor",
        ("resource monitor", "low memory", "available memory", "system resources", "gdi"),
        ("OK", "Dismiss", "Close"),
    ),
    (
        "rebuild_confirm",
        ("rebuild", "do you want to rebuild", "confirm", "regenerate", "update model"),
        ("Yes", "OK"),
    ),
    (
        "welcome_recovery_whats_new",
        ("welcome to solidworks", "document recovery", "what's new", "whats new", "auto-recover"),
        ("Close", "Cancel"),
    ),
]


def _is_windows() -> bool:
    return sys.platform == "win32"


def _get_sldworks_pids() -> list[int]:
    """Return PIDs of all running SLDWORKS.exe processes."""
    try:
        import psutil  # type: ignore

        pids: list[int] = []
        for proc in psutil.process_iter(["pid", "name"]):
            name = (proc.info.get("name") or "").lower()
            if name == "sldworks.exe":
                pids.append(int(proc.info["pid"]))
        return pids
    except Exception:
        return []


def _enumerate_sldworks_popups() -> list[dict[str, Any]]:
    """Enumerate visible Win32 #32770 / popup dialogs owned by SLDWORKS.exe."""
    if not _is_windows():
        return []

    sw_pids = set(_get_sldworks_pids())
    if not sw_pids:
        return []

    dialogs: list[dict[str, Any]] = []
    try:
        import win32gui  # type: ignore
        import win32process  # type: ignore

        def _enum_cb(hwnd: int, _extra: Any) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid not in sw_pids:
                return
            cls_name = win32gui.GetClassName(hwnd) or ""
            title = win32gui.GetWindowText(hwnd) or ""
            # Match standard Win32 #32770 dialogs or SolidWorks popup dialogs
            is_dialog = cls_name == "#32770" or (
                cls_name.startswith("Afx:") and "dialog" in cls_name.lower()
            )
            if not is_dialog:
                return

            rect = win32gui.GetWindowRect(hwnd)
            body_texts: list[str] = []
            buttons: list[dict[str, Any]] = []

            def _child_cb(chwnd: int, _cextra: Any) -> None:
                if not win32gui.IsWindowVisible(chwnd):
                    return
                c_cls = (win32gui.GetClassName(chwnd) or "").lower()
                c_text = (win32gui.GetWindowText(chwnd) or "").strip()
                if not c_text:
                    return
                if "button" in c_cls:
                    buttons.append({"hwnd": chwnd, "text": c_text})
                elif "static" in c_cls or "edit" in c_cls:
                    body_texts.append(c_text)

            try:
                win32gui.EnumChildWindows(hwnd, _child_cb, None)
            except Exception:
                pass

            # Enrich via pywinauto UIA if Win32 child enumeration found no buttons
            if not buttons:
                try:
                    from pywinauto import Application  # type: ignore

                    app = Application(backend="uia").connect(handle=hwnd, timeout=1.0)
                    dlg = app.window(handle=hwnd)
                    for ctrl in dlg.descendants(control_type="Button"):
                        txt = (ctrl.window_text() or "").strip()
                        if txt:
                            buttons.append({"hwnd": ctrl.handle, "text": txt})
                    if not body_texts:
                        for ctrl in dlg.descendants(control_type="Text"):
                            txt = (ctrl.window_text() or "").strip()
                            if txt and txt != title:
                                body_texts.append(txt)
                except Exception:
                    pass

            dialogs.append(
                {
                    "hwnd": hwnd,
                    "pid": pid,
                    "class_name": cls_name,
                    "title": title,
                    "body_text": "\n".join(body_texts),
                    "buttons": [b["text"] for b in buttons],
                    "button_handles": buttons,
                    "rect": list(rect),
                }
            )

        win32gui.EnumWindows(_enum_cb, None)
    except Exception as exc:
        logger.debug("Popup enumeration failed: %s", exc)

    return dialogs


def _match_allowlist(dialog: dict[str, Any]) -> tuple[str, str] | None:
    """Return (rule_name, button_to_click) if dialog matches safe allowlist, else None."""
    haystack = f"{dialog.get('title', '')} {dialog.get('body_text', '')}".lower()
    available_buttons = dialog.get("buttons", [])
    lower_map = {b.strip().lower(): b for b in available_buttons}

    for rule_name, keywords, preferred_buttons in SAFE_DIALOG_ALLOWLIST:
        if any(kw in haystack for kw in keywords):
            for pref in preferred_buttons:
                # Exact match or accelerator-stripped match (e.g. "&OK" -> "ok")
                pref_l = pref.lower()
                for btn_l, orig in lower_map.items():
                    cleaned = btn_l.replace("&", "").strip()
                    if cleaned == pref_l:
                        return rule_name, orig
    return None


def _click_button_on_dialog(hwnd: int, button_name: str) -> dict[str, Any]:
    """Click a named button on a dialog using pywinauto, with Win32 BM_CLICK fallback."""
    if not _is_windows():
        return {"ok": False, "error": "Not running on Windows"}

    target_clean = button_name.replace("&", "").strip().lower()

    # 1. Primary: pywinauto win32/uia
    for backend in ("win32", "uia"):
        try:
            from pywinauto import Application  # type: ignore

            app = Application(backend=backend).connect(handle=hwnd, timeout=1.5)
            dlg = app.window(handle=hwnd)
            for ctrl in dlg.descendants(control_type="Button") if backend == "uia" else dlg.children():
                txt = (ctrl.window_text() or "").replace("&", "").strip().lower()
                if txt == target_clean:
                    try:
                        ctrl.click_input()
                    except Exception:
                        ctrl.click()
                    return {"ok": True, "backend": backend, "clicked": ctrl.window_text()}
        except Exception:
            continue

    # 2. Fallback: Win32 BM_CLICK
    try:
        import win32con  # type: ignore
        import win32gui  # type: ignore

        found_hwnd: list[int] = []

        def _find_btn(chwnd: int, _extra: Any) -> None:
            cls = (win32gui.GetClassName(chwnd) or "").lower()
            txt = (win32gui.GetWindowText(chwnd) or "").replace("&", "").strip().lower()
            if "button" in cls and txt == target_clean:
                found_hwnd.append(chwnd)

        win32gui.EnumChildWindows(hwnd, _find_btn, None)
        if found_hwnd:
            win32gui.PostMessage(found_hwnd[0], win32con.BM_CLICK, 0, 0)
            return {"ok": True, "backend": "win32_bm_click", "clicked": button_name}
    except Exception as exc:
        return {"ok": False, "error": f"Failed clicking '{button_name}': {exc}"}

    return {"ok": False, "error": f"Button '{button_name}' not found on dialog {hwnd}"}


def _capture_unknown_dialog_alert(dialog: dict[str, Any]) -> dict[str, Any]:
    """Capture cropped JPEG of unknown dialog and append metadata to logs/watchdog_alert.json."""
    logs_dir = ensure_logs_dir()
    ts = datetime.now(timezone.utc)
    ts_slug = ts.strftime("%Y%m%dT%H%M%SZ")
    jpg_path = logs_dir / f"watchdog_alert_{ts_slug}_{dialog['hwnd']}.jpg"

    screenshot_saved = False
    rect = dialog.get("rect", [])
    if len(rect) == 4:
        try:
            from PIL import ImageGrab  # type: ignore

            left, top, right, bottom = rect
            if right > left and bottom > top:
                img = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
                img.convert("RGB").save(jpg_path, format="JPEG", quality=85)
                screenshot_saved = True
        except Exception as exc:
            logger.warning("Failed to capture popup screenshot: %s", exc)

    alert_entry = {
        "timestamp_utc": ts.isoformat(),
        "hwnd": dialog["hwnd"],
        "pid": dialog["pid"],
        "class_name": dialog["class_name"],
        "title": dialog["title"],
        "body_text": dialog["body_text"],
        "buttons": dialog["buttons"],
        "rect": rect,
        "screenshot_path": str(jpg_path) if screenshot_saved else None,
        "action": "alert_only_no_blind_click",
    }

    existing: list[dict[str, Any]] = []
    if ALERT_LOG_PATH.exists():
        try:
            data = json.loads(ALERT_LOG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                existing = data
        except Exception:
            existing = []

    existing.append(alert_entry)
    # Keep last 100 alerts
    existing = existing[-100:]
    ALERT_LOG_PATH.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return alert_entry


class SolidWorksPopupWatchdog:
    """Background thread watchdog polling every 1.5s for SolidWorks popups."""

    def __init__(self, poll_interval_sec: float = POLL_INTERVAL_SEC) -> None:
        self.poll_interval_sec = poll_interval_sec
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._seen_unknown: set[tuple[int, str]] = set()
        self._recent_actions: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="sw-popup-watchdog", daemon=True)
        self._thread.start()
        logger.info("SolidWorks popup watchdog started (interval=%.1fs)", self.poll_interval_sec)

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        logger.info("SolidWorks popup watchdog stopped")

    def poll_once(self) -> dict[str, Any]:
        """Run one poll cycle: dismiss allowlisted popups, alert on unknown popups."""
        dialogs = _enumerate_sldworks_popups()
        dismissed: list[dict[str, Any]] = []
        alerts: list[dict[str, Any]] = []

        for dlg in dialogs:
            match = _match_allowlist(dlg)
            if match is not None:
                rule_name, btn = match
                res = _click_button_on_dialog(dlg["hwnd"], btn)
                record = {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "rule": rule_name,
                    "title": dlg["title"],
                    "button": btn,
                    "result": res,
                }
                dismissed.append(record)
                with self._lock:
                    self._recent_actions.append(record)
                    self._recent_actions = self._recent_actions[-50:]
            else:
                key = (int(dlg["hwnd"]), str(dlg["title"]))
                if key not in self._seen_unknown:
                    self._seen_unknown.add(key)
                    alert = _capture_unknown_dialog_alert(dlg)
                    alerts.append(alert)

        return {
            "sldworks_pids": _get_sldworks_pids(),
            "open_popups": [
                {k: v for k, v in d.items() if k != "button_handles"} for d in dialogs
            ],
            "dismissed": dismissed,
            "new_alerts": alerts,
        }

    def get_recent_actions(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._recent_actions)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception as exc:
                logger.warning("Watchdog poll error: %s", exc)
            self._stop_event.wait(self.poll_interval_sec)


_DEFAULT_WATCHDOG = SolidWorksPopupWatchdog()


def start_watchdog(poll_interval_sec: float = POLL_INTERVAL_SEC) -> SolidWorksPopupWatchdog:
    """Start the module-level background popup watchdog."""
    _DEFAULT_WATCHDOG.poll_interval_sec = poll_interval_sec
    _DEFAULT_WATCHDOG.start()
    return _DEFAULT_WATCHDOG


def stop_watchdog() -> None:
    """Stop the module-level background popup watchdog."""
    _DEFAULT_WATCHDOG.stop()


def sw_check_popups() -> dict[str, Any]:
    """Inspect any open Win32 #32770/popup dialogs owned by SLDWORKS.exe and recent alerts."""
    dialogs = _enumerate_sldworks_popups()
    alerts: list[dict[str, Any]] = []
    if ALERT_LOG_PATH.exists():
        try:
            data = json.loads(ALERT_LOG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                alerts = data[-10:]
        except Exception:
            pass
    return {
        "platform": sys.platform,
        "sldworks_pids": _get_sldworks_pids(),
        "open_popups": [
            {k: v for k, v in d.items() if k != "button_handles"} for d in dialogs
        ],
        "recent_dismissals": _DEFAULT_WATCHDOG.get_recent_actions()[-10:],
        "recent_alerts": alerts,
    }


def sw_click_popup(button_name: str, hwnd: int | None = None) -> dict[str, Any]:
    """Click a named button on an open SolidWorks popup dialog."""
    dialogs = _enumerate_sldworks_popups()
    if not dialogs:
        return {"ok": False, "error": "No open SolidWorks popup dialogs found"}

    target = None
    if hwnd is not None:
        for d in dialogs:
            if d["hwnd"] == hwnd:
                target = d
                break
        if target is None:
            return {"ok": False, "error": f"Dialog hwnd={hwnd} not found"}
    else:
        target = dialogs[0]

    res = _click_button_on_dialog(target["hwnd"], button_name)
    res["title"] = target["title"]
    res["hwnd"] = target["hwnd"]
    return res


def sw_apply_silent_com_defaults(sw_app: Any | None = None) -> dict[str, Any]:
    """Configure SolidWorks COM user preferences for unattended/silent operation."""
    if not _is_windows():
        return {"ok": False, "skipped": True, "reason": "Not running on Windows"}

    applied: list[str] = []
    errors: list[str] = []

    try:
        if sw_app is None:
            import pythoncom  # type: ignore
            import win32com.client  # type: ignore

            pythoncom.CoInitialize()
            sw_app = win32com.client.GetActiveObject("SldWorks.Application")
    except Exception as exc:
        return {"ok": False, "error": f"Could not attach to SldWorks.Application: {exc}"}

    # Keep SolidWorks visible and responsive to automation while suppressing noisy prompts
    for attr, val in (("UserControl", True), ("Visible", True)):
        try:
            setattr(sw_app, attr, val)
            applied.append(f"app.{attr}={val}")
        except Exception as exc:
            errors.append(f"app.{attr}: {exc}")

    # Common SolidWorks swUserPreferenceToggle_e enum IDs
    # (wrapped individually so SW version differences never abort the batch)
    toggle_prefs = {
        "swShowWelcomeDialog_363": (363, False),
        "swPerformanceFeedback_258": (258, False),
        "swBackupEnable_164": (164, False),
        "swSaveReminder_165": (165, False),
        "swLargeAssemblyModeAuto_125": (125, False),
    }
    for name, (enum_id, val) in toggle_prefs.items():
        try:
            sw_app.SetUserPreferenceToggle(enum_id, val)
            applied.append(f"{name}={val}")
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    return {"ok": True, "applied": applied, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description="SolidWorks Popup Watchdog")
    parser.add_argument("--dry-run", action="store_true", help="Run one check and exit")
    parser.add_argument("--once", action="store_true", help="Poll once and exit")
    parser.add_argument("--interval", type=float, default=POLL_INTERVAL_SEC)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.dry_run or args.once:
        result = _DEFAULT_WATCHDOG.poll_once() if args.once else sw_check_popups()
        print(json.dumps(result, indent=2))
        return 0

    start_watchdog(args.interval)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        stop_watchdog()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
