"""YouTube URL normalization, metadata preview, and MP3 conversion logic."""

from __future__ import annotations

import json
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from backend.config import QUALITY_PRESETS
from backend.engine import CREATE_NO_WINDOW, BinaryPaths, EngineManager

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}

INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
PROGRESS_PERCENT_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")


class FriendlyConversionError(Exception):
    """User-facing error message written in plain Traditional Chinese."""

    def __init__(self, message: str, retryable_with_update: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable_with_update = retryable_with_update


@dataclass(frozen=True)
class VideoInfo:
    """Preview information displayed before/during conversion."""

    video_id: str
    title: str
    channel: str
    duration_seconds: int
    duration_text: str
    thumbnail_url: str
    clean_url: str
    suggested_filename: str


def format_duration(seconds: int | float | None) -> str:
    """Format seconds into MM:SS or H:MM:SS."""
    if seconds is None or seconds <= 0:
        return "未知長度"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def sanitize_filename(name: str, fallback: str = "youtube_audio") -> str:
    """Clean a string so it is safe as a Windows filename (without extension)."""
    cleaned = INVALID_FILENAME_CHARS.sub("_", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if cleaned.lower().endswith(".mp3"):
        cleaned = cleaned[:-4].strip(" .")
    if not cleaned:
        return fallback
    return cleaned[:160]


def normalize_youtube_url(raw_url: str) -> str:
    """Validate and normalize a YouTube URL to single-video form."""
    text = (raw_url or "").strip()
    if not text:
        raise FriendlyConversionError("請先貼上 YouTube 影片網址。")

    if not text.startswith(("http://", "https://")):
        if any(host in text.lower() for host in ("youtube.com", "youtu.be")):
            text = "https://" + text.lstrip("/")
        else:
            raise FriendlyConversionError("這看起來不是有效的 YouTube 網址，請重新複製一次。")

    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        raise FriendlyConversionError("目前只支援 YouTube 網址（youtube.com 或 youtu.be）。")

    path = parsed.path or "/"
    query = parse_qs(parsed.query)

    if path.startswith("/playlist") and "v" not in query:
        raise FriendlyConversionError(
            "這是整份「播放清單」的網址，目前只支援單首下載；請點進想下載的那部影片後再複製網址！"
        )

    if "youtu.be" in host:
        video_id = path.strip("/").split("/")[0]
        if not video_id:
            raise FriendlyConversionError("這個 youtu.be 短網址不完整，請重新複製影片網址。")
        return f"https://www.youtube.com/watch?v={video_id}"

    if path.startswith("/shorts/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            return f"https://www.youtube.com/watch?v={parts[1]}"

    if path.startswith("/live/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            return f"https://www.youtube.com/watch?v={parts[1]}"

    if path == "/watch":
        video_ids = query.get("v")
        if not video_ids or not video_ids[0]:
            raise FriendlyConversionError("網址中找不到影片編號，請確認是否複製完整。")
        clean_query = urlencode({"v": video_ids[0]})
        return urlunparse(("https", "www.youtube.com", "/watch", "", clean_query, ""))

    raise FriendlyConversionError("無法辨識這個 YouTube 網址格式，請點進影片播放頁面再複製網址。")


def translate_ytdlp_error(raw_output: str) -> FriendlyConversionError:
    """Translate raw yt-dlp/ffmpeg stderr into clear Traditional Chinese."""
    lower = (raw_output or "").lower()

    if "private video" in lower or "this video is private" in lower:
        return FriendlyConversionError("這部影片設為「私人影片」，無法下載喔。")
    if "video unavailable" in lower or "this video is no longer available" in lower:
        return FriendlyConversionError("找不到這部影片，可能已被作者刪除或設為不公開。")
    if "members-only" in lower or "join this channel" in lower:
        return FriendlyConversionError("這部影片是頻道會員專屬內容，無法直接下載。")
    if "live event will begin" in lower or "is_live" in lower or "premieres in" in lower:
        return FriendlyConversionError("這部影片目前是直播中或尚未首播，請等結束後再試。")
    if "sign in to confirm" in lower or "confirm you’re not a bot" in lower or "confirm you're not a bot" in lower:
        return FriendlyConversionError(
            "YouTube 暫時啟動了人機驗證防護，請稍等幾分鐘後再試一次，或先換其他影片。",
            retryable_with_update=True,
        )
    if "age-restricted" in lower or "confirm your age" in lower:
        return FriendlyConversionError("這部影片有年齡限制（須登入 YouTube 驗證），暫時無法直接下載。")
    if "copyright" in lower:
        return FriendlyConversionError("這部影片因版權限制無法下載。")
    if "urlopen error" in lower or "timed out" in lower or "getaddrinfo failed" in lower or "connection" in lower:
        return FriendlyConversionError("網路連線不穩或無法連上 YouTube，請檢查網路狀態後再試。")
    if "ffmpeg" in lower and ("not found" in lower or "postprocessing" in lower):
        return FriendlyConversionError("音訊轉檔元件（FFmpeg）發生異常，請確認程式資料夾是否完整。")
    if "no space left" in lower:
        return FriendlyConversionError("電腦硬碟空間不足，請清理空間或更換存檔資料夾。")
    if "permission denied" in lower:
        return FriendlyConversionError("沒有權限寫入這個儲存資料夾，請換成「下載」或「桌面」資料夾再試。")

    return FriendlyConversionError(
        "下載或轉檔時遇到暫時性問題（可能是 YouTube 剛改版或網路波動），請再試一次。",
        retryable_with_update=True,
    )


def resolve_unique_output_path(output_dir: Path, desired_stem: str) -> Path:
    """Return a non-colliding .mp3 path inside output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = sanitize_filename(desired_stem)
    candidate = output_dir / f"{stem}.mp3"
    counter = 2
    while candidate.exists():
        candidate = output_dir / f"{stem} ({counter}).mp3"
        counter += 1
    return candidate


def _build_base_ytdlp_args(binaries: BinaryPaths) -> list[str]:
    args = [
        str(binaries.ytdlp),
        "--no-playlist",
        "--no-warnings",
        "--encoding",
        "utf-8",
    ]
    if binaries.ffmpeg_dir is not None:
        args.extend(["--ffmpeg-location", str(binaries.ffmpeg_dir)])
    if binaries.deno is not None:
        args.extend(["--js-runtimes", f"deno:{binaries.deno}"])
    return args


class YouTubeMP3Converter:
    """High-level single-video info fetcher and MP3 converter with auto-repair."""

    def __init__(self, engine: EngineManager | None = None) -> None:
        self.engine = engine or EngineManager()
        self._cancel_event = threading.Event()
        self._active_process: subprocess.Popen[str] | None = None
        self._proc_lock = threading.Lock()

    def cancel(self) -> None:
        """Cancel an in-progress conversion cleanly."""
        self._cancel_event.set()
        with self._proc_lock:
            proc = self._active_process
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    def fetch_info(self, raw_url: str, allow_auto_repair: bool = True) -> VideoInfo:
        """Fetch metadata preview for a single YouTube video."""
        clean_url = normalize_youtube_url(raw_url)
        binaries = self.engine.get_binaries()
        env = self.engine.build_subprocess_env(binaries)

        cmd = _build_base_ytdlp_args(binaries) + [
            "--dump-single-json",
            "--skip-download",
            clean_url,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=45,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            err = translate_ytdlp_error(proc.stderr or proc.stdout)
            if allow_auto_repair and err.retryable_with_update:
                updated, _ = self.engine.update_ytdlp(force=True)
                if updated:
                    return self.fetch_info(clean_url, allow_auto_repair=False)
            raise err

        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise FriendlyConversionError("讀取影片資訊失敗，請確認網址是否正確。") from exc

        if data.get("is_live"):
            raise FriendlyConversionError("這部影片正在直播中，請等直播結束後再下載轉檔。")

        title = str(data.get("title") or "YouTube 音訊")
        channel = str(data.get("uploader") or data.get("channel") or "YouTube")
        duration = int(data.get("duration") or 0)
        video_id = str(data.get("id") or "")
        thumbnail = str(data.get("thumbnail") or "")
        if not thumbnail and video_id:
            thumbnail = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

        return VideoInfo(
            video_id=video_id,
            title=title,
            channel=channel,
            duration_seconds=duration,
            duration_text=format_duration(duration),
            thumbnail_url=thumbnail,
            clean_url=clean_url,
            suggested_filename=sanitize_filename(title),
        )

    def convert_to_mp3(
        self,
        raw_url: str,
        output_dir: Path,
        quality: str = "high",
        custom_filename: str | None = None,
        on_progress: Callable[[float, str], None] | None = None,
        allow_auto_repair: bool = True,
    ) -> Path:
        """Download and convert a single YouTube video to MP3."""
        self._cancel_event.clear()
        clean_url = normalize_youtube_url(raw_url)
        preset = QUALITY_PRESETS.get(quality, QUALITY_PRESETS["high"])
        ffmpeg_quality = preset["ffmpeg_quality"]

        if on_progress:
            on_progress(5.0, "正在準備下載與轉檔工具…")

        binaries = self.engine.get_binaries()
        if binaries.ffmpeg_dir is None:
            raise FriendlyConversionError("找不到轉檔元件 FFmpeg，請確認程式資料夾完整後重試。")
        env = self.engine.build_subprocess_env(binaries)

        target_stem = sanitize_filename(custom_filename) if custom_filename else None
        if target_stem:
            final_mp3 = resolve_unique_output_path(output_dir, target_stem)
            out_template = str(final_mp3.with_suffix(".%(ext)s"))
        else:
            output_dir.mkdir(parents=True, exist_ok=True)
            out_template = str(output_dir / "%(title)s.%(ext)s")
            final_mp3 = None

        cmd = _build_base_ytdlp_args(binaries) + [
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            ffmpeg_quality,
            "--embed-metadata",
            "--embed-thumbnail",
            "--convert-thumbnails",
            "jpg",
            "--no-quiet",
            "--newline",
            "--progress",
            "-o",
            out_template,
            "--print",
            "after_move:filepath",
            clean_url,
        ]

        if on_progress:
            on_progress(10.0, "正在連線至 YouTube 下載音訊…")

        stderr_and_stdout_lines: list[str] = []
        printed_filepath: str | None = None
        last_percent = 10.0
        download_finished = False

        def _emit_progress(pct: float, status: str) -> None:
            nonlocal last_percent
            rounded = float(round(max(last_percent, min(99.0, pct)), 1))
            if rounded == last_percent and pct < 82.0:
                return
            last_percent = rounded
            if on_progress:
                on_progress(rounded, status)

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=CREATE_NO_WINDOW,
        )
        with self._proc_lock:
            self._active_process = proc

        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if self._cancel_event.is_set():
                    raise FriendlyConversionError("已取消本次轉換。")

                line = raw_line.strip()
                if not line:
                    continue
                stderr_and_stdout_lines.append(line)

                match = PROGRESS_PERCENT_RE.search(line)
                if match and not download_finished:
                    dl_pct = float(match.group(1))
                    if dl_pct >= 100.0:
                        download_finished = True
                        _emit_progress(82.0, "正在轉換成 MP3 格式…")
                    else:
                        overall = 15.0 + (dl_pct * 0.65)
                        _emit_progress(overall, "正在下載音訊…")
                elif "[ThumbnailsConvertor]" in line or "Writing video thumbnail" in line:
                    _emit_progress(14.0, "正在準備音訊與封面…")
                elif "[ExtractAudio]" in line:
                    download_finished = True
                    _emit_progress(86.0, "正在轉換成 MP3 格式…")
                elif "[Metadata]" in line or "[EmbedThumbnail]" in line:
                    download_finished = True
                    _emit_progress(94.0, "正在寫入歌曲資訊與封面…")
                elif line.lower().endswith(".mp3") and Path(line).exists():
                    printed_filepath = line

            returncode = proc.wait()
        finally:
            with self._proc_lock:
                self._active_process = None

        if self._cancel_event.is_set():
            raise FriendlyConversionError("已取消本次轉換。")

        if returncode != 0:
            joined = "\n".join(stderr_and_stdout_lines[-30:])
            err = translate_ytdlp_error(joined)
            if allow_auto_repair and err.retryable_with_update:
                if on_progress:
                    on_progress(12.0, "偵測到 YouTube 可能有調整，正在自動更新引擎並重試…")
                updated, _ = self.engine.update_ytdlp(force=True)
                if updated:
                    return self.convert_to_mp3(
                        clean_url,
                        output_dir=output_dir,
                        quality=quality,
                        custom_filename=custom_filename,
                        on_progress=on_progress,
                        allow_auto_repair=False,
                    )
            raise err

        resolved = Path(printed_filepath) if printed_filepath else final_mp3
        if resolved is None or not resolved.exists():
            mp3_files = sorted(
                output_dir.glob("*.mp3"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if mp3_files:
                resolved = mp3_files[0]
            else:
                raise FriendlyConversionError("轉檔似乎完成了，但在資料夾裡找不到產生的 MP3 檔案。")

        if on_progress:
            on_progress(100.0, "轉換完成！")
        return resolved
