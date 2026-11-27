"""Persistent user configuration management."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

QualityLevel = Literal["high", "medium", "low"]
ThemeMode = Literal["light", "dark"]

APP_FOLDER_NAME = "YouTubeMP3Converter"

QUALITY_PRESETS: dict[str, dict[str, str]] = {
    "high": {
        "label": "高音質",
        "description": "音質最好（推薦，約 320 kbps）",
        "ffmpeg_quality": "320K",
    },
    "medium": {
        "label": "中音質",
        "description": "標準均衡（約 192 kbps）",
        "ffmpeg_quality": "192K",
    },
    "low": {
        "label": "低音質",
        "description": "檔案最小（省空間，約 128 kbps）",
        "ffmpeg_quality": "128K",
    },
}


def get_app_data_dir() -> Path:
    """Return a writable per-user application data directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data)
    else:
        base = Path.home() / "AppData" / "Local"
    app_dir = base / APP_FOLDER_NAME
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


def _get_windows_downloads_folder() -> Path | None:
    """Query Windows Known Folder API for the user's real Downloads directory."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_Downloads: {374DE290-123F-4565-9164-39C4925E467B}
        downloads_guid = GUID(
            0x374DE290,
            0x123F,
            0x4565,
            (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B),
        )
        out_path = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(downloads_guid),
            0,
            None,
            ctypes.byref(out_path),
        )
        if hr == 0 and out_path.value:
            path = Path(out_path.value)
            ctypes.windll.ole32.CoTaskMemFree(out_path)
            return path
    except Exception:
        return None
    return None


def get_default_downloads_dir() -> Path:
    """Return the user's Windows Downloads folder, falling back safely."""
    candidates = [
        _get_windows_downloads_folder(),
        Path.home() / "Downloads",
        Path.home(),
        Path.cwd(),
    ]
    for candidate in candidates:
        if candidate is None:
            continue
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return Path.cwd()


@dataclass
class AppConfig:
    """User-configurable settings persisted across sessions."""

    quality: QualityLevel = "high"
    output_dir: str = ""
    theme: ThemeMode = "light"
    last_ytdlp_update_check: float = 0.0

    def __post_init__(self) -> None:
        if self.quality not in QUALITY_PRESETS:
            self.quality = "high"
        if self.theme not in ("light", "dark"):
            self.theme = "light"
        if not self.output_dir:
            self.output_dir = str(get_default_downloads_dir())


class ConfigManager:
    """Load and save AppConfig safely as UTF-8 JSON."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or (get_app_data_dir() / "config.json")

    def load(self) -> AppConfig:
        """Load configuration from disk, returning defaults on error."""
        if not self.config_path.exists():
            cfg = AppConfig()
            self.save(cfg)
            return cfg
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppConfig()
            cfg = AppConfig(
                quality=raw.get("quality", "high"),
                output_dir=raw.get("output_dir", ""),
                theme=raw.get("theme", "light"),
                last_ytdlp_update_check=float(raw.get("last_ytdlp_update_check", 0.0) or 0.0),
            )
            if not Path(cfg.output_dir).exists():
                try:
                    Path(cfg.output_dir).mkdir(parents=True, exist_ok=True)
                except OSError:
                    cfg.output_dir = str(get_default_downloads_dir())
            return cfg
        except (OSError, ValueError, TypeError):
            return AppConfig()

    def save(self, config: AppConfig) -> AppConfig:
        """Persist configuration atomically to disk."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.config_path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(asdict(config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self.config_path)
        return config
