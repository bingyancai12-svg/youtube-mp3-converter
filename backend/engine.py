"""Binary management, silent auto-update, and self-repair for yt-dlp & FFmpeg."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from backend.config import ConfigManager, get_app_data_dir

YTDLP_RELEASE_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
UPDATE_CHECK_INTERVAL_SECONDS = 12 * 3600

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def get_bundle_root() -> Path:
    """Return the root directory where bundled resources/binaries live."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_exe_dir() -> Path:
    """Return directory containing the running executable or project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class BinaryPaths:
    """Resolved paths to external tools used for conversion."""

    ytdlp: Path
    ffmpeg_dir: Path | None
    deno: Path | None


class EngineManager:
    """Manages yt-dlp.exe, ffmpeg.exe, and deno.exe independently of app install location."""

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
        app_data_dir: Path | None = None,
        bundle_bin_dirs: list[Path] | None = None,
    ) -> None:
        self.config_manager = config_manager or ConfigManager()
        self.app_data_dir = app_data_dir or get_app_data_dir()
        self.writable_bin_dir = self.app_data_dir / "bin"
        self.writable_bin_dir.mkdir(parents=True, exist_ok=True)
        self._update_lock = threading.Lock()
        self._is_updating = False

        if bundle_bin_dirs is not None:
            self.bundle_bin_dirs = bundle_bin_dirs
        else:
            exe_dir = get_exe_dir()
            self.bundle_bin_dirs = [
                get_bundle_root() / "bin",
                exe_dir / "bin",
                exe_dir / "_internal" / "bin",
            ]

    @property
    def is_updating(self) -> bool:
        return self._is_updating

    def _find_bundled_file(self, filename: str) -> Path | None:
        for directory in self.bundle_bin_dirs:
            candidate = directory / filename
            if candidate.is_file():
                return candidate
        return None

    def ensure_ytdlp_present(self) -> Path:
        """Ensure yt-dlp.exe exists in the writable AppData bin directory."""
        target = self.writable_bin_dir / "yt-dlp.exe"
        if target.is_file() and target.stat().st_size > 1_000_000:
            return target

        bundled = self._find_bundled_file("yt-dlp.exe")
        if bundled is not None:
            shutil.copy2(bundled, target)
            return target

        path_ytdlp = shutil.which("yt-dlp")
        if path_ytdlp:
            return Path(path_ytdlp)

        self._download_ytdlp_binary(target)
        return target

    def find_ffmpeg_dir(self) -> Path | None:
        """Locate directory containing ffmpeg.exe (bundled, writable, or PATH)."""
        bundled = self._find_bundled_file("ffmpeg.exe")
        if bundled is not None:
            return bundled.parent
        writable = self.writable_bin_dir / "ffmpeg.exe"
        if writable.is_file():
            return writable.parent
        system_ffmpeg = shutil.which("ffmpeg")
        if system_ffmpeg:
            return Path(system_ffmpeg).resolve().parent
        return None

    def find_deno(self) -> Path | None:
        """Locate deno.exe for YouTube JS challenge solving."""
        bundled = self._find_bundled_file("deno.exe")
        if bundled is not None:
            return bundled
        writable = self.writable_bin_dir / "deno.exe"
        if writable.is_file():
            return writable
        system_deno = shutil.which("deno")
        if system_deno:
            return Path(system_deno)
        return None

    def get_binaries(self) -> BinaryPaths:
        """Return resolved BinaryPaths, initializing writable yt-dlp.exe if needed."""
        return BinaryPaths(
            ytdlp=self.ensure_ytdlp_present(),
            ffmpeg_dir=self.find_ffmpeg_dir(),
            deno=self.find_deno(),
        )

    def build_subprocess_env(self, binaries: BinaryPaths) -> dict[str, str]:
        """Build an environment dict with binary folders prepended to PATH."""
        env = os.environ.copy()
        extra_paths: list[str] = [str(self.writable_bin_dir)]
        if binaries.ffmpeg_dir is not None:
            extra_paths.append(str(binaries.ffmpeg_dir))
        if binaries.deno is not None:
            extra_paths.append(str(binaries.deno.parent))
        seen: set[str] = set()
        unique_paths: list[str] = []
        for p in extra_paths:
            norm = os.path.normcase(p)
            if norm not in seen:
                seen.add(norm)
                unique_paths.append(p)
        env["PATH"] = os.pathsep.join(unique_paths) + os.pathsep + env.get("PATH", "")
        return env

    def _download_ytdlp_binary(self, destination: Path) -> None:
        """Download latest yt-dlp.exe atomically to destination."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = destination.with_suffix(".download.tmp")
        req = urllib.request.Request(
            YTDLP_RELEASE_URL,
            headers={"User-Agent": "YouTubeMP3Converter/1.0"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status}")
            with open(tmp_file, "wb") as f:
                shutil.copyfileobj(resp, f)
        if tmp_file.stat().st_size < 1_000_000:
            tmp_file.unlink(missing_ok=True)
            raise RuntimeError("Downloaded yt-dlp.exe looks incomplete.")
        tmp_file.replace(destination)

    def update_ytdlp(self, force: bool = False) -> tuple[bool, str]:
        """Update yt-dlp.exe if interval elapsed or force=True."""
        with self._update_lock:
            cfg = self.config_manager.load()
            now = time.time()
            if not force and (now - cfg.last_ytdlp_update_check) < UPDATE_CHECK_INTERVAL_SECONDS:
                return True, "已是最新狀態"

            self._is_updating = True
            try:
                ytdlp_path = self.ensure_ytdlp_present()
                can_self_update = (
                    ytdlp_path.parent.resolve() == self.writable_bin_dir.resolve()
                    and ytdlp_path.name.lower() == "yt-dlp.exe"
                )
                if can_self_update:
                    proc = subprocess.run(
                        [str(ytdlp_path), "-U"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=60,
                        creationflags=CREATE_NO_WINDOW,
                    )
                    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
                    if proc.returncode == 0:
                        cfg.last_ytdlp_update_check = now
                        self.config_manager.save(cfg)
                        if "Updated yt-dlp" in output or "Updating to" in output:
                            return True, "轉換引擎已更新至最新版本"
                        return True, "轉換引擎已是最新版本"

                target = self.writable_bin_dir / "yt-dlp.exe"
                self._download_ytdlp_binary(target)
                cfg.last_ytdlp_update_check = now
                self.config_manager.save(cfg)
                return True, "轉換引擎已更新至最新版本"
            except Exception as exc:
                return False, f"檢查更新時略過：{exc}"
            finally:
                self._is_updating = False

    def start_background_update(
        self,
        on_done: Callable[[bool, str], None] | None = None,
    ) -> threading.Thread:
        """Run silent background update check without blocking UI startup."""

        def _worker() -> None:
            ok, msg = self.update_ytdlp(force=False)
            if on_done is not None:
                try:
                    on_done(ok, msg)
                except Exception:
                    pass

        thread = threading.Thread(target=_worker, name="ytdlp-bg-updater", daemon=True)
        thread.start()
        return thread
