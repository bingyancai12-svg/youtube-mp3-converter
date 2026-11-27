"""PyWebView JS-Python bridge API."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any

import webview

from backend.config import AppConfig, ConfigManager
from backend.converter import FriendlyConversionError, YouTubeMP3Converter
from backend.engine import EngineManager

CF_UNICODETEXT = 13


def read_windows_clipboard_text() -> str:
    """Read Unicode text from Windows clipboard safely using Win32 API."""
    if os.name != "nt":
        return ""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_bool
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_bool

    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_bool

    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


class DesktopAPI:
    """Methods exposed to the frontend UI via window.pywebview.api."""

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
        engine: EngineManager | None = None,
        converter: YouTubeMP3Converter | None = None,
    ) -> None:
        self.config_manager = config_manager or ConfigManager()
        self.engine = engine or EngineManager(config_manager=self.config_manager)
        self.converter = converter or YouTubeMP3Converter(engine=self.engine)
        self._window: webview.Window | None = None
        self._convert_lock = threading.Lock()
        self._is_converting = False

    def attach_window(self, window: webview.Window) -> None:
        """Bind the active pywebview window for dialog and event dispatch."""
        self._window = window

    def emit(self, payload: dict[str, Any]) -> None:
        """Push an event JSON object to the frontend JS handler."""
        if self._window is None:
            return
        try:
            serialized = json.dumps(payload, ensure_ascii=False)
            self._window.evaluate_js(f"window.__onAppEvent && window.__onAppEvent({serialized});")
        except Exception:
            pass

    def get_config(self) -> dict[str, Any]:
        """Return persisted user settings."""
        cfg = self.config_manager.load()
        return asdict(cfg)

    def save_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Update and persist partial configuration fields."""
        cfg = self.config_manager.load()
        updated = AppConfig(
            quality=patch.get("quality", cfg.quality),
            output_dir=patch.get("output_dir", cfg.output_dir),
            theme=patch.get("theme", cfg.theme),
            last_ytdlp_update_check=cfg.last_ytdlp_update_check,
        )
        self.config_manager.save(updated)
        return asdict(updated)

    def paste_clipboard(self) -> dict[str, Any]:
        """Return clipboard text so non-technical users can click one paste button."""
        try:
            text = read_windows_clipboard_text().strip()
            return {"ok": True, "text": text}
        except Exception:
            return {"ok": False, "text": ""}

    def pick_folder(self) -> dict[str, Any]:
        """Open native Windows folder selection dialog and save selection."""
        if self._window is None:
            return {"ok": False}
        cfg = self.config_manager.load()
        dialog_type = getattr(getattr(webview, "FileDialog", None), "FOLDER", None)
        if dialog_type is None:
            dialog_type = getattr(webview, "FOLDER_DIALOG")

        result = self._window.create_file_dialog(dialog_type, directory=cfg.output_dir)
        if not result:
            return {"ok": False, "path": ""}

        chosen = str(result[0])
        cfg.output_dir = chosen
        self.config_manager.save(cfg)
        return {"ok": True, "path": chosen}

    def fetch_video_info(self, raw_url: str) -> dict[str, Any]:
        """Fetch single-video metadata preview."""
        try:
            info = self.converter.fetch_info(raw_url)
            return {"ok": True, "info": asdict(info)}
        except FriendlyConversionError as exc:
            return {"ok": False, "error": exc.message}
        except Exception:
            return {"ok": False, "error": "讀取影片資訊時發生異常，請確認網址與網路連線後再試。"}

    def start_convert(
        self,
        raw_url: str,
        quality: str = "high",
        custom_filename: str = "",
    ) -> dict[str, Any]:
        """Start MP3 download & conversion in a background thread."""
        with self._convert_lock:
            if self._is_converting:
                return {"ok": False, "error": "目前正在轉換另一首歌，請稍候完成。"}
            self._is_converting = True

        cfg = self.config_manager.load()
        if quality in ("high", "medium", "low") and quality != cfg.quality:
            cfg.quality = quality  # type: ignore[assignment]
            self.config_manager.save(cfg)

        output_dir = Path(cfg.output_dir)

        def _worker() -> None:
            try:
                def _on_progress(pct: float, status: str) -> None:
                    self.emit({"type": "progress", "percent": pct, "status": status})

                saved_path = self.converter.convert_to_mp3(
                    raw_url=raw_url,
                    output_dir=output_dir,
                    quality=quality,
                    custom_filename=custom_filename or None,
                    on_progress=_on_progress,
                )
                self.emit(
                    {
                        "type": "done",
                        "filepath": str(saved_path),
                        "filename": saved_path.name,
                    }
                )
            except FriendlyConversionError as exc:
                self.emit({"type": "error", "message": exc.message})
            except Exception:
                self.emit(
                    {
                        "type": "error",
                        "message": "轉換過程中發生未預期的錯誤，請再試一次或更換影片。",
                    }
                )
            finally:
                with self._convert_lock:
                    self._is_converting = False

        threading.Thread(target=_worker, name="mp3-converter", daemon=True).start()
        return {"ok": True}

    def cancel_convert(self) -> dict[str, Any]:
        """Cancel the active conversion."""
        self.converter.cancel()
        return {"ok": True}

    def open_folder(self, target_path: str) -> dict[str, Any]:
        """Open Windows Explorer and highlight the converted MP3 file if present."""
        path = Path(target_path) if target_path else Path(self.config_manager.load().output_dir)
        try:
            if os.name == "nt":
                if path.is_file():
                    subprocess.Popen(["explorer", "/select,", str(path)])
                elif path.is_dir():
                    os.startfile(str(path))
                else:
                    fallback = Path(self.config_manager.load().output_dir)
                    fallback.mkdir(parents=True, exist_ok=True)
                    os.startfile(str(fallback))
            return {"ok": True}
        except Exception:
            return {"ok": False}

    def trigger_update(self) -> dict[str, Any]:
        """Run a manual engine update check from the footer link."""
        self.emit({"type": "engine_status", "visible": True, "text": "正在檢查轉換引擎更新…"})
        ok, msg = self.engine.update_ytdlp(force=True)
        self.emit(
            {
                "type": "engine_status",
                "visible": True,
                "text": msg if ok else "暫時無法檢查更新（不影響本地使用）",
                "auto_hide_ms": 3500,
            }
        )
        return {"ok": ok, "message": msg}
