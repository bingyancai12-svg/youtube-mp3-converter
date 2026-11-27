"""Application entry point for YouTube 轉 MP3 小幫手."""

from __future__ import annotations

import ctypes
import os
import sys
import webbrowser
from pathlib import Path

import webview

from backend.api import DesktopAPI
from backend.engine import get_bundle_root, get_exe_dir

WEBVIEW2_DOWNLOAD_URL = "https://developer.microsoft.com/zh-tw/microsoft-edge/webview2/#download-section"


def get_ui_index_path() -> Path:
    """Resolve ui/index.html dynamically regardless of where the app folder is placed."""
    exe_dir = get_exe_dir()
    for candidate in (
        get_bundle_root() / "ui" / "index.html",
        exe_dir / "ui" / "index.html",
        exe_dir / "_internal" / "ui" / "index.html",
    ):
        if candidate.is_file():
            return candidate
    return Path(__file__).resolve().parent / "ui" / "index.html"


def show_friendly_startup_error(title: str, message: str, offer_webview2_link: bool = False) -> None:
    """Display a native Windows message box instead of crashing silently."""
    if os.name != "nt":
        print(f"{title}: {message}", file=sys.stderr)
        return
    flags = 0x00000010 | (0x00000004 if offer_webview2_link else 0x00000000)
    res = ctypes.windll.user32.MessageBoxW(None, message, title, flags)
    if offer_webview2_link and res == 6:  # IDYES
        webbrowser.open(WEBVIEW2_DOWNLOAD_URL)


def main() -> None:
    ui_path = get_ui_index_path()
    if not ui_path.is_file():
        show_friendly_startup_error(
            "找不到介面檔案",
            "程式資料夾似乎不完整（找不到 ui/index.html），請確認有完整複製整個資料夾（包含 _internal 資料夾）。",
        )
        sys.exit(1)

    api = DesktopAPI()

    window = webview.create_window(
        title="YouTube 轉 MP3 小幫手",
        url=ui_path.as_uri(),
        js_api=api,
        width=800,
        height=740,
        min_size=(620, 620),
        resizable=True,
    )
    api.attach_window(window)

    def _on_loaded() -> None:
        def _on_update_done(ok: bool, msg: str) -> None:
            if ok and "已更新" in msg:
                api.emit(
                    {
                        "type": "engine_status",
                        "visible": True,
                        "text": "轉換引擎已自動更新至最新版",
                        "auto_hide_ms": 4000,
                    }
                )

        api.engine.start_background_update(on_done=_on_update_done)

    window.events.loaded += _on_loaded

    try:
        webview.start(debug=False)
    except Exception as exc:
        err_text = str(exc).lower()
        if "webview2" in err_text or "edge" in err_text:
            show_friendly_startup_error(
                "需要系統視窗元件",
                "這台 Windows 電腦缺少「Microsoft Edge WebView2」內建視窗元件。\n\n"
                "要現在打開微軟官方下載頁面安裝嗎？（安裝只需要 1 分鐘，裝好即可使用）",
                offer_webview2_link=True,
            )
        else:
            show_friendly_startup_error(
                "無法啟動程式",
                f"開啟視窗時遇到問題：{exc}\n\n請確認程式資料夾是否完整。",
            )
        sys.exit(1)


if __name__ == "__main__":
    main()
