"""
clova_clone_note.py
클로바노트 클론 앱 진입점

실행 방법:
    python clova_clone_note.py

필요 패키지 설치:
    pip install openai-whisper sounddevice soundfile numpy
    pip install pyobjc-framework-Cocoa   # Dock 이름/아이콘용 (macOS)
    brew install ffmpeg                  # 오디오 처리용 (macOS)
"""

import sys
import os

# macOS 애플리케이션(.app) 구동 시 기본 PATH에 Homebrew 경로가 누락되는 문제 방지 (ffmpeg 에러 해결)
os.environ["PATH"] += os.pathsep + "/opt/homebrew/bin" + os.pathsep + "/usr/local/bin"

# 현재 파일 위치를 sys.path에 추가 (모듈 임포트용)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_BASE      = os.path.dirname(os.path.abspath(__file__))
_ICON_PNG  = os.path.join(_BASE, "assets", "icon.png")
_ICON_ICNS = os.path.join(_BASE, "assets", "AppIcon.icns")
APP_NAME   = "클로바노트"


# ────────────────────────────────────────────────────────────
# 의존성 체크
# ────────────────────────────────────────────────────────────

def check_dependencies():
    """필수 패키지 설치 여부 확인."""
    missing = []
    try:
        import whisper  # noqa: F401
    except ImportError:
        missing.append("openai-whisper")
    try:
        import sounddevice  # noqa: F401
    except ImportError:
        missing.append("sounddevice")
    try:
        import soundfile  # noqa: F401
    except ImportError:
        missing.append("soundfile")

    if missing:
        print("=" * 60)
        print("  누락된 패키지가 있습니다. 아래 명령어로 설치하세요:")
        print()
        print(f"  pip install {' '.join(missing)}")
        print()
        print("  ffmpeg도 필요합니다 (미설치 시):")
        print("  brew install ffmpeg")
        print("=" * 60)
        sys.exit(1)


# ────────────────────────────────────────────────────────────
# macOS Dock 이름 + 아이콘 설정
# ────────────────────────────────────────────────────────────

def _set_macos_dock(app_name: str, icns_path: str):
    """
    pyobjc(AppKit)를 이용해 Dock 아이콘과 앱 이름을 설정합니다.
    pyobjc가 없으면 안내 메시지를 출력하고 건너뜁니다.

    설치: pip install pyobjc-framework-Cocoa
    """
    try:
        from AppKit import NSApplication, NSImage, NSApp   # type: ignore
        from Foundation import NSBundle                    # type: ignore

        # Dock 아이콘 변경
        if os.path.exists(icns_path):
            ns_img = NSImage.alloc().initByReferencingFile_(icns_path)
            if ns_img and ns_img.isValid():
                NSApp.setApplicationIconImage_(ns_img)

        # Dock / 메뉴바 앱 이름 변경 (Info.plist 런타임 덮어쓰기)
        bundle = NSBundle.mainBundle()
        info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
        if info is not None:
            info["CFBundleName"]        = app_name
            info["CFBundleDisplayName"] = app_name

    except ImportError:
        print(
            "[정보] Dock 이름/아이콘을 변경하려면 pyobjc를 설치하세요:\n"
            "       pip install pyobjc-framework-Cocoa"
        )
    except Exception as e:
        print(f"[경고] Dock 설정 중 오류: {e}")


# ────────────────────────────────────────────────────────────
# 메인 함수
# ────────────────────────────────────────────────────────────

def main():
    check_dependencies()

    import tkinter as tk
    from tkinter import messagebox
    from ui.main_window import MainWindow

    app = MainWindow()

    # ── 1) tkinter 창 아이콘 (PNG) ──────────────────────────
    try:
        _icon_img = tk.PhotoImage(file=_ICON_PNG)
        app.iconphoto(True, _icon_img)
    except Exception:
        pass

    # ── 2) macOS Dock 아이콘 + 이름 (pyobjc) ────────────────
    _set_macos_dock(app_name=APP_NAME, icns_path=_ICON_ICNS)

    # ── 3) 창 중앙 배치 ─────────────────────────────────────
    app.update_idletasks()
    w  = app.winfo_width()
    h  = app.winfo_height()
    sw = app.winfo_screenwidth()
    sh = app.winfo_screenheight()
    app.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

    # ── 4) 종료 핸들러 ──────────────────────────────────────
    def on_close():
        if hasattr(app, "_recorder") and app._recorder.is_recording:
            if messagebox.askyesno(
                "종료 확인",
                "녹음 중입니다. 종료하면 현재 녹음이 저장됩니다.\n종료하시겠습니까?",
            ):
                app._recorder.stop()
                app.destroy()
        elif hasattr(app, "_transcriber") and app._transcriber.is_transcribing:
            if messagebox.askyesno(
                "종료 확인",
                "현재 STT 변환이 진행 중입니다. 지금 종료하면 변환 중인 텍스트가 저장되지 않습니다.\n정말 종료하시겠습니까?",
            ):
                app.destroy()
        else:
            app.destroy()

    app.protocol("WM_DELETE_WINDOW", on_close)
    app.mainloop()


if __name__ == "__main__":
    main()