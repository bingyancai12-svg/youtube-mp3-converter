"""Unit tests for URL normalization, filename safety, error translation, and conversion flow."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from backend.config import ConfigManager
from backend.converter import (
    FriendlyConversionError,
    YouTubeMP3Converter,
    format_duration,
    normalize_youtube_url,
    resolve_unique_output_path,
    sanitize_filename,
    translate_ytdlp_error,
)
from backend.engine import EngineManager


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ&start_radio=1",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://youtu.be/dQw4w9WgXcQ?si=abc123&t=42",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://m.youtube.com/watch?v=abcDEF12345&index=3",
            "https://www.youtube.com/watch?v=abcDEF12345",
        ),
        (
            "https://music.youtube.com/watch?v=abcDEF12345&list=PL123",
            "https://www.youtube.com/watch?v=abcDEF12345",
        ),
        (
            "https://www.youtube.com/shorts/xyz987654",
            "https://www.youtube.com/watch?v=xyz987654",
        ),
        (
            "youtube.com/watch?v=xyz987654",
            "https://www.youtube.com/watch?v=xyz987654",
        ),
    ],
)
def test_normalize_youtube_url_single_track(raw_url: str, expected: str) -> None:
    assert normalize_youtube_url(raw_url) == expected


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "https://www.google.com/search?q=music",
        "https://www.youtube.com/playlist?list=PL123456789",
        "https://youtu.be/",
        "https://www.youtube.com/watch",
    ],
)
def test_normalize_youtube_url_rejects_invalid_and_pure_playlists(bad_url: str) -> None:
    with pytest.raises(FriendlyConversionError):
        normalize_youtube_url(bad_url)


def test_sanitize_filename_removes_windows_illegal_chars() -> None:
    assert sanitize_filename('My: "Best" <Song> / 2026?.mp3') == "My_ _Best_ _Song_ _ 2026_"
    assert sanitize_filename("   ...   ") == "youtube_audio"


def test_format_duration() -> None:
    assert format_duration(0) == "未知長度"
    assert format_duration(65) == "1:05"
    assert format_duration(3661) == "1:01:01"


def test_resolve_unique_output_path_avoids_overwrite(tmp_path: Path) -> None:
    (tmp_path / "song.mp3").write_bytes(b"1")
    (tmp_path / "song (2).mp3").write_bytes(b"2")
    next_path = resolve_unique_output_path(tmp_path, "song")
    assert next_path == tmp_path / "song (3).mp3"


def test_translate_ytdlp_error_marks_update_retryable() -> None:
    err_private = translate_ytdlp_error("ERROR: [youtube] abc: Private video.")
    assert "私人影片" in err_private.message
    assert err_private.retryable_with_update is False

    err_bot = translate_ytdlp_error("ERROR: Sign in to confirm you're not a bot")
    assert err_bot.retryable_with_update is True

    err_unknown = translate_ytdlp_error("ERROR: Unable to extract js player nsig")
    assert err_unknown.retryable_with_update is True


def test_fetch_info_auto_repairs_on_failure(tmp_path: Path) -> None:
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    bin_dir = tmp_path / "bundle_bin"
    bin_dir.mkdir()
    ytdlp = bin_dir / "yt-dlp.exe"
    ytdlp.write_bytes(b"0" * 1_500_000)
    (bin_dir / "ffmpeg.exe").write_bytes(b"0" * 100)

    engine = EngineManager(
        config_manager=cfg_mgr,
        app_data_dir=tmp_path / "appdata",
        bundle_bin_dirs=[bin_dir],
    )
    converter = YouTubeMP3Converter(engine=engine)

    fail_proc = MagicMock(returncode=1, stdout="", stderr="ERROR: Unable to extract nsig")
    ok_payload = json.dumps(
        {
            "id": "dQw4w9WgXcQ",
            "title": "Test Song / Demo",
            "uploader": "Test Channel",
            "duration": 212,
            "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
            "is_live": False,
        }
    )
    ok_proc = MagicMock(returncode=0, stdout=ok_payload, stderr="")

    with (
        patch("backend.converter.subprocess.run", side_effect=[fail_proc, ok_proc]) as mock_run,
        patch.object(engine, "update_ytdlp", return_value=(True, "updated")) as mock_update,
    ):
        info = converter.fetch_info("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RD123")

    assert mock_update.called
    assert mock_run.call_count == 2
    assert info.video_id == "dQw4w9WgXcQ"
    assert info.duration_text == "3:32"
    assert info.suggested_filename == "Test Song _ Demo"


def test_convert_to_mp3_reports_single_monotonic_progress_without_duplicate_percent(
    tmp_path: Path,
) -> None:
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    bin_dir = tmp_path / "bundle_bin"
    bin_dir.mkdir()
    (bin_dir / "yt-dlp.exe").write_bytes(b"0" * 1_500_000)
    (bin_dir / "ffmpeg.exe").write_bytes(b"0" * 100)

    engine = EngineManager(
        config_manager=cfg_mgr,
        app_data_dir=tmp_path / "appdata",
        bundle_bin_dirs=[bin_dir],
    )
    converter = YouTubeMP3Converter(engine=engine)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    target_mp3 = out_dir / "demo.mp3"
    target_mp3.write_bytes(b"ID3")

    fake_lines = [
        "[ThumbnailsConvertor] Converting thumbnail to jpg\n",
        "[download]  50.0% of 1.00MiB at 500KiB/s\n",
        "[download] 100% of 1.00MiB in 00:02\n",
        "[ExtractAudio] Destination: demo.mp3\n",
        "[Metadata] Adding metadata to demo.mp3\n",
        "[EmbedThumbnail] Adding thumbnail to demo.mp3\n",
        f"{target_mp3}\n",
    ]
    fake_proc = MagicMock()
    fake_proc.stdout = iter(fake_lines)
    fake_proc.wait.return_value = 0

    events: list[tuple[float, str]] = []
    with patch("backend.converter.subprocess.Popen", return_value=fake_proc):
        result = converter.convert_to_mp3(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            output_dir=out_dir,
            custom_filename="demo",
            on_progress=lambda pct, msg: events.append((pct, msg)),
        )

    assert result == target_mp3
    percents = [pct for pct, _ in events]
    assert percents == sorted(percents)
    assert percents[0] < 20.0
    assert 82.0 in percents
    assert 86.0 in percents
    assert 94.0 in percents
    assert percents[-1] == 100.0
    # Status messages should never display a second competing percentage
    for _, msg in events:
        assert "%" not in msg
