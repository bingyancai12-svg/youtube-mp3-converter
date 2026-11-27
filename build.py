"""Download external binaries (yt-dlp, FFmpeg, Deno), build app icon, and package with PyInstaller."""

from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN_DIR = ROOT / "bin"
ASSETS_DIR = ROOT / "assets"

YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
FFMPEG_ZIP_URL = "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
DENO_ZIP_URL = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"


def create_app_icon(ico_path: Path) -> None:
    """Create a clean 64x64 coral-red rounded square icon with a white music note."""
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    size = 64
    pixels = bytearray(size * size * 4)

    def set_px(x: int, y: int, r: int, g: int, b: int, a: int = 255) -> None:
        if 0 <= x < size and 0 <= y < size:
            idx = (y * size + x) * 4
            pixels[idx : idx + 4] = bytes((r, g, b, a))

    radius = 14
    for y in range(size):
        for x in range(size):
            dx = max(radius - x, 0, x - (size - 1 - radius))
            dy = max(radius - y, 0, y - (size - 1 - radius))
            if dx * dx + dy * dy <= radius * radius:
                set_px(x, y, 239, 68, 68, 255)

    for y in range(size):
        for x in range(size):
            nx = (x - 24) / 8.0
            ny = (y - 44) / 6.0
            in_head = (nx * nx + ny * ny) <= 1.0
            in_stem = 28 <= x <= 32 and 16 <= y <= 44
            in_flag = 32 <= x <= 44 and 16 <= y <= 24 and (y - 16) <= (x - 32) * 0.7 + 4
            if in_head or in_stem or in_flag:
                set_px(x, y, 255, 255, 255, 255)

    raw_rows = b"".join(b"\x00" + pixels[y * size * 4 : (y + 1) * size * 4] for y in range(size))

    def png_chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + png_chunk(b"IDAT", zlib.compress(raw_rows, 9))
        + png_chunk(b"IEND", b"")
    )
    ico_header = struct.pack("<HHH", 0, 1, 1)
    ico_entry = struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(png_bytes), 22)
    ico_path.write_bytes(ico_header + ico_entry + png_bytes)


def download_file(url: str, dest: Path) -> None:
    """Download a URL to dest atomically."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    print(f"Downloading {url} -> {dest.name} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "YouTubeMP3Builder/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        with open(tmp, "wb") as f:
            shutil.copyfileobj(resp, f)
    tmp.replace(dest)


def ensure_binaries() -> None:
    """Ensure yt-dlp.exe, ffmpeg.exe, ffprobe.exe, and deno.exe exist in bin/."""
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    ytdlp_exe = BIN_DIR / "yt-dlp.exe"
    if not ytdlp_exe.is_file():
        download_file(YTDLP_URL, ytdlp_exe)

    ffmpeg_exe = BIN_DIR / "ffmpeg.exe"
    ffprobe_exe = BIN_DIR / "ffprobe.exe"
    if not ffmpeg_exe.is_file() or not ffprobe_exe.is_file():
        zip_path = BIN_DIR / "ffmpeg.zip"
        download_file(FFMPEG_ZIP_URL, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                base = Path(member).name.lower()
                if base in ("ffmpeg.exe", "ffprobe.exe"):
                    target = BIN_DIR / base
                    with zf.open(member) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        zip_path.unlink(missing_ok=True)

    deno_exe = BIN_DIR / "deno.exe"
    if not deno_exe.is_file():
        zip_path = BIN_DIR / "deno.zip"
        download_file(DENO_ZIP_URL, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                if Path(member).name.lower() == "deno.exe":
                    with zf.open(member) as src, open(deno_exe, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        zip_path.unlink(missing_ok=True)


def run_pyinstaller() -> Path:
    """Bundle application into dist/YouTube轉MP3小幫手/."""
    ico_path = ASSETS_DIR / "app.ico"
    create_app_icon(ico_path)

    app_name = "YouTube轉MP3小幫手"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        app_name,
        "--icon",
        str(ico_path),
        "--add-data",
        f"{ROOT / 'ui'};ui",
        "--add-data",
        f"{BIN_DIR};bin",
        str(ROOT / "app.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)
    return ROOT / "dist" / app_name


def main() -> None:
    args = set(sys.argv[1:])
    if "--package-only" not in args:
        ensure_binaries()
    if "--download-only" not in args:
        dist_dir = run_pyinstaller()
        print(f"\nBuild complete! Portable folder ready at: {dist_dir}")


if __name__ == "__main__":
    main()
