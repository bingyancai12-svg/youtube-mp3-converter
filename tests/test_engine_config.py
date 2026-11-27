"""Unit tests for configuration persistence and engine binary management."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.config import AppConfig, ConfigManager
from backend.engine import EngineManager


def test_config_manager_roundtrip_and_defaults(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    mgr = ConfigManager(cfg_path)

    default_cfg = mgr.load()
    assert default_cfg.quality == "high"
    assert default_cfg.theme == "light"
    assert Path(default_cfg.output_dir).exists()

    custom_dir = tmp_path / "my_music"
    custom_dir.mkdir()
    mgr.save(AppConfig(quality="medium", output_dir=str(custom_dir), theme="dark"))

    reloaded = mgr.load()
    assert reloaded.quality == "medium"
    assert reloaded.theme == "dark"
    assert reloaded.output_dir == str(custom_dir)


def test_config_manager_recovers_from_corrupt_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{broken json", encoding="utf-8")

    mgr = ConfigManager(cfg_path)
    cfg = mgr.load()
    assert cfg.quality == "high"
    assert cfg.theme == "light"


def test_engine_copies_bundled_ytdlp_to_writable_dir(tmp_path: Path) -> None:
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    bundle_bin = tmp_path / "任意位置 中文 資料夾" / "bin"
    bundle_bin.mkdir(parents=True)
    (bundle_bin / "yt-dlp.exe").write_bytes(b"X" * 1_200_000)
    (bundle_bin / "ffmpeg.exe").write_bytes(b"F" * 100)
    (bundle_bin / "deno.exe").write_bytes(b"D" * 100)

    appdata = tmp_path / "appdata"
    engine = EngineManager(
        config_manager=cfg_mgr,
        app_data_dir=appdata,
        bundle_bin_dirs=[bundle_bin],
    )

    binaries = engine.get_binaries()
    assert binaries.ytdlp == appdata / "bin" / "yt-dlp.exe"
    assert binaries.ytdlp.is_file()
    assert binaries.ffmpeg_dir == bundle_bin
    assert binaries.deno == bundle_bin / "deno.exe"


def test_engine_respects_update_interval_unless_forced(tmp_path: Path) -> None:
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    cfg = cfg_mgr.load()
    cfg.last_ytdlp_update_check = time.time()
    cfg_mgr.save(cfg)

    bundle_bin = tmp_path / "bundle_bin"
    bundle_bin.mkdir()
    (bundle_bin / "yt-dlp.exe").write_bytes(b"X" * 1_200_000)

    engine = EngineManager(
        config_manager=cfg_mgr,
        app_data_dir=tmp_path / "appdata",
        bundle_bin_dirs=[bundle_bin],
    )

    with patch("backend.engine.subprocess.run") as mock_run:
        ok, _ = engine.update_ytdlp(force=False)
        assert ok is True
        assert mock_run.call_count == 0

        mock_run.return_value = MagicMock(returncode=0, stdout="yt-dlp is up to date", stderr="")
        ok_force, _ = engine.update_ytdlp(force=True)
        assert ok_force is True
        assert mock_run.call_count == 1
