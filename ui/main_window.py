"""
ui/main_window.py
메인 창 — 사이드바(녹음 목록) + 우측 패널(녹음 + 변환)
"""

import tkinter as tk
from tkinter import ttk, messagebox
import uuid
import os
import sys
import time

# 프로젝트 루트를 경로에 추가
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import AudioRecorder, Transcriber, StorageManager, RecordingSession, AVAILABLE_MODELS
from ui.recording_panel import RecordingPanel
from ui.transcript_panel import TranscriptPanel


# ── 색상 팔레트 ─────────────────────────────────────────
BG_DARK    = "#0F1117"
BG_CARD    = "#1A1D2E"
BG_SIDEBAR = "#13162A"
BG_SURFACE = "#252840"
ACCENT     = "#7C6AFA"
ACCENT_DIM = "#3D3875"
TEXT_PRI   = "#F0F0F8"
TEXT_SEC   = "#9899BD"
TEXT_DIM   = "#5A5B7A"
RED_REC    = "#FF4757"
SEL_BG     = "#2D2F50"


DATA_DIR       = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
RECORDINGS_DIR = os.path.join(DATA_DIR, "recordings")


class MainWindow(tk.Tk):
    """
    앱 메인 창
    ┌─────────────────────────────────────────────────────┐
    │ 사이드바 (녹음 목록)   │ 녹음 패널 + 변환 텍스트 패널 │
    └─────────────────────────────────────────────────────┘
    """

    APP_TITLE = "클로바노트"
    WIN_WIDTH = 1120
    WIN_HEIGHT = 720
    SIDEBAR_W = 280

    def __init__(self):
        super().__init__()
        self.title(self.APP_TITLE)
        self.geometry(f"{self.WIN_WIDTH}x{self.WIN_HEIGHT}")
        self.minsize(800, 540)
        self.configure(bg=BG_DARK)

        # macOS 다크 타이틀바
        try:
            self.tk.call("tk::unsupported::MacWindowStyle", "style", self, "document", "closeBox collapseBox resizeBox")
        except Exception:
            pass

        # 핵심 컴포넌트 초기화
        self._storage = StorageManager(DATA_DIR)
        self._recorder = AudioRecorder(RECORDINGS_DIR)
        self._transcriber = Transcriber(model_name="large-v3-turbo")

        # 오디오 레벨 콜백 연결
        self._recorder.on_audio_level    = self._on_audio_level
        self._recorder.on_empty_recording = self._on_empty_recording

        # STT 콜백 연결
        self._transcriber.on_model_loading     = self._on_model_loading
        self._transcriber.on_loading_progress  = self._on_loading_progress
        self._transcriber.on_model_loaded      = self._on_model_loaded
        self._transcriber.on_transcribe_start  = self._on_transcribe_start
        self._transcriber.on_transcribe_progress = self._on_transcribe_progress
        self._transcriber.on_transcribe_done   = self._on_transcribe_done
        self._transcriber.on_error             = self._on_stt_error

        # 로딩 배너 상태
        self._loading_banner_visible = False
        self._loading_estimated: float = 0.0
        self._loading_is_cached: bool = True

        self._current_audio_path: str = ""
        self._selected_session_id: str | None = None
        self._current_transcribing_session_id: str | None = None  # 현재 STT 중인 세션 ID

        self._build_ui()
        self._refresh_sidebar()

        # 앱 시작 시: in_progress 상태인 세션 → interrupted 로 보정
        self._fix_interrupted_sessions()

        # 앱 시작과 함께 모델 미리 로드 (백그라운드)
        self._transcriber.preload_model()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        # 스타일 설정
        self._style_ttk()

        # ── 모델 로딩 배너 (최상단) ──
        self._loading_banner = self._build_loading_banner(self)
        # pack은 필요할 때만 (숨김 상태로 시작)

        # ── 레이아웃: 사이드바 + 메인 영역 ──
        paned = tk.PanedWindow(
            self,
            orient="horizontal",
            bg=BG_DARK,
            sashwidth=1,
            sashrelief="flat",
            borderwidth=0,
        )
        paned.pack(fill="both", expand=True)

        # 사이드바
        sidebar = self._build_sidebar(paned)
        paned.add(sidebar, minsize=220, width=self.SIDEBAR_W)

        # 우측 영역
        right = self._build_right_panel(paned)
        paned.add(right, minsize=540)

    def _build_sidebar(self, parent) -> tk.Frame:
        sidebar = tk.Frame(parent, bg=BG_SIDEBAR)

        # 앱 로고 영역
        logo_frame = tk.Frame(sidebar, bg=BG_SIDEBAR, pady=20, padx=20)
        logo_frame.pack(fill="x")

        tk.Label(
            logo_frame,
            text="🎵 클로바노트",
            font=("SF Pro Display", 16, "bold"),
            bg=BG_SIDEBAR,
            fg=ACCENT,
        ).pack(anchor="w")
        tk.Label(
            logo_frame,
            text="한국어 음성 인식",
            font=("SF Pro Text", 11),
            bg=BG_SIDEBAR,
            fg=TEXT_DIM,
        ).pack(anchor="w")

        # 구분선
        tk.Frame(sidebar, bg=BG_SURFACE, height=1).pack(fill="x")

        # 녹음 목록 헤더
        list_header = tk.Frame(sidebar, bg=BG_SIDEBAR, padx=16, pady=10)
        list_header.pack(fill="x")
        tk.Label(
            list_header,
            text="녹음 목록",
            font=("SF Pro Text", 12, "bold"),
            bg=BG_SIDEBAR,
            fg=TEXT_SEC,
        ).pack(side="left")

        # 녹음 목록 스크롤 영역
        list_frame = tk.Frame(sidebar, bg=BG_SIDEBAR)
        list_frame.pack(fill="both", expand=True)

        scroll = tk.Scrollbar(list_frame, bg=BG_SURFACE, troughcolor=BG_DARK)
        scroll.pack(side="right", fill="y")

        self._listbox = tk.Listbox(
            list_frame,
            bg=BG_SIDEBAR,
            fg=TEXT_PRI,
            selectbackground=SEL_BG,
            selectforeground=TEXT_PRI,
            activestyle="none",
            relief="flat",
            bd=0,
            font=("SF Pro Text", 13),
            highlightthickness=0,
            yscrollcommand=scroll.set,
        )
        self._listbox.pack(fill="both", expand=True)
        scroll.configure(command=self._listbox.yview)
        self._listbox.bind("<<ListboxSelect>>", self._on_session_select)

        # 하단: 삭제 버튼
        bottom = tk.Frame(sidebar, bg=BG_SIDEBAR, pady=10, padx=12)
        bottom.pack(fill="x", side="bottom")
        tk.Button(
            bottom,
            text="🗑  선택 삭제",
            font=("SF Pro Text", 11),
            bg=BG_SURFACE,
            fg=TEXT_SEC,
            activebackground=RED_REC,
            activeforeground=TEXT_PRI,
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=5,
            bd=0,
            command=self._delete_selected,
        ).pack(fill="x")

        return sidebar

    def _build_right_panel(self, parent) -> tk.Frame:
        right = tk.Frame(parent, bg=BG_DARK)

        # 위: 녹음 컨트롤
        self._rec_panel = RecordingPanel(right)
        self._rec_panel.pack(fill="x", padx=0, pady=0)
        self._rec_panel.on_start        = self._on_rec_start
        self._rec_panel.on_pause        = self._on_rec_pause
        self._rec_panel.on_resume       = self._on_rec_resume
        self._rec_panel.on_stop         = self._on_rec_stop
        self._rec_panel.on_model_change = self._on_model_change

        # 구분선
        tk.Frame(right, bg=BG_SURFACE, height=1).pack(fill="x")

        # 아래: 변환 텍스트
        self._transcript_panel = TranscriptPanel(right)
        self._transcript_panel.pack(fill="both", expand=True)
        self._transcript_panel.on_text_changed = self._on_text_changed
        self._transcript_panel.on_retry        = self._on_retry_transcription

        return right

    def _build_loading_banner(self, parent) -> tk.Frame:
        """
        모델 로딩 중 표시되는 상단 배너.
        - 로딩 유형 (다운로드 vs RAM 불러오기)
        - 경과 시간 / 예상 남은 시간
        - 진행 바
        """
        BANNER_BG   = "#1E1B3A"
        BANNER_ACC  = "#7C6AFA"
        ORANGE      = "#F39C12"
        DOWNLOAD_BG = "#1A2A1A"

        banner = tk.Frame(parent, bg=BANNER_BG, pady=0)

        # 아이콘 + 제목 행
        top_row = tk.Frame(banner, bg=BANNER_BG, padx=20, pady=10)
        top_row.pack(fill="x")

        self._banner_icon_lbl = tk.Label(
            top_row, text="⏳",
            font=("SF Pro Text", 16),
            bg=BANNER_BG, fg=ORANGE,
        )
        self._banner_icon_lbl.pack(side="left")

        text_col = tk.Frame(top_row, bg=BANNER_BG)
        text_col.pack(side="left", padx=(10, 0), fill="x", expand=True)

        self._banner_title_lbl = tk.Label(
            text_col, text="모델 로드 중...",
            font=("SF Pro Display", 13, "bold"),
            bg=BANNER_BG, fg=TEXT_PRI, anchor="w",
        )
        self._banner_title_lbl.pack(fill="x")

        self._banner_sub_lbl = tk.Label(
            text_col, text="",
            font=("SF Pro Text", 11),
            bg=BANNER_BG, fg=TEXT_SEC, anchor="w",
        )
        self._banner_sub_lbl.pack(fill="x")

        # 시간 표시 행
        time_row = tk.Frame(banner, bg=BANNER_BG)
        time_row.pack(fill="x", padx=20, pady=(0, 6))

        self._banner_elapsed_lbl = tk.Label(
            time_row, text="경과: 0초",
            font=("SF Mono", 11),
            bg=BANNER_BG, fg=BANNER_ACC,
        )
        self._banner_elapsed_lbl.pack(side="left")

        self._banner_remain_lbl = tk.Label(
            time_row, text="",
            font=("SF Mono", 11),
            bg=BANNER_BG, fg=TEXT_SEC,
        )
        self._banner_remain_lbl.pack(side="left", padx=(16, 0))

        self._banner_pct_lbl = tk.Label(
            time_row, text="",
            font=("SF Mono", 11, "bold"),
            bg=BANNER_BG, fg=BANNER_ACC,
        )
        self._banner_pct_lbl.pack(side="right")

        # 진행 바
        bar_frame = tk.Frame(banner, bg=BANNER_BG)
        bar_frame.pack(fill="x", padx=20, pady=(0, 12))

        bar_bg = tk.Frame(bar_frame, bg=BG_SURFACE, height=6)
        bar_bg.pack(fill="x")

        self._banner_bar_fill = tk.Frame(bar_bg, bg=BANNER_ACC, height=6)
        self._banner_bar_fill.place(x=0, y=0, relheight=1.0, relwidth=0.0)

        # 구분선
        tk.Frame(banner, bg=BG_SURFACE, height=1).pack(fill="x")

        return banner

    def _show_loading_banner(self, title: str, sub: str, icon: str = "⏳"):
        self._banner_title_lbl.configure(text=title)
        self._banner_sub_lbl.configure(text=sub)
        self._banner_icon_lbl.configure(text=icon)
        self._banner_elapsed_lbl.configure(text="경과: 0초")
        self._banner_remain_lbl.configure(text="")
        self._banner_pct_lbl.configure(text="")
        self._banner_bar_fill.place(relwidth=0.0)
        if not self._loading_banner_visible:
            self._loading_banner.pack(fill="x", before=self.winfo_children()[1])
            self._loading_banner_visible = True

    def _hide_loading_banner(self):
        if self._loading_banner_visible:
            self._loading_banner.pack_forget()
            self._loading_banner_visible = False

    def _update_loading_banner(self, elapsed: float, estimated: float, is_cached: bool):
        """0.5초마다 호출되어 배너 시간/진행바 업데이트."""
        # 경과 시간
        e_min, e_sec = divmod(int(elapsed), 60)
        if e_min > 0:
            elapsed_str = f"경과: {e_min}분 {e_sec:02d}초"
        else:
            elapsed_str = f"경과: {e_sec}초"

        # 남은 시간
        remaining = max(estimated - elapsed, 0)
        r_min, r_sec = divmod(int(remaining), 60)
        if remaining <= 0:
            remain_str = "거의 완료..."
        elif r_min > 0:
            remain_str = f"남은 시간: 약 {r_min}분 {r_sec:02d}초"
        else:
            remain_str = f"남은 시간: 약 {r_sec}초"

        # 진행률
        pct = min(elapsed / estimated, 0.97) if estimated > 0 else 0.0
        pct_str = f"{int(pct * 100)}%"

        self._banner_elapsed_lbl.configure(text=elapsed_str)
        self._banner_remain_lbl.configure(text=remain_str)
        self._banner_pct_lbl.configure(text=pct_str)
        self._banner_bar_fill.place(relwidth=pct)

    def _style_ttk(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=BG_SURFACE,
            background=BG_SURFACE,
            foreground=TEXT_PRI,
            arrowcolor=TEXT_SEC,
            bordercolor=BG_SURFACE,
            darkcolor=BG_SURFACE,
            lightcolor=BG_SURFACE,
            selectbackground=ACCENT,
            selectforeground=TEXT_PRI,
        )

    # ──────────────────────────────────────────
    # 녹음 이벤트 핸들러
    # ──────────────────────────────────────────

    def _on_rec_start(self):
        self._current_audio_path = self._recorder.start()

    def _on_rec_pause(self):
        self._recorder.pause()

    def _on_rec_resume(self):
        self._recorder.resume()

    def _on_rec_stop(self, elapsed: float):
        audio_path = self._recorder.stop()
        if not audio_path:
            return

        # 세션 생성 및 저장 (pending 상태로 시작)
        session_id = str(uuid.uuid4())
        session = RecordingSession(
            session_id=session_id,
            audio_path=audio_path,
            duration=elapsed,
            model_used=self._transcriber.current_model,
            transcription_status="pending",
        )
        self._storage.add_session(session)
        self._refresh_sidebar()
        self._select_session(session_id)
        self._current_transcribing_session_id = session_id  # 이제 STT 시작

        # STT 시작
        self._transcript_panel.show_transcribing(self._transcriber.current_model)
        lang_code = self._rec_panel.get_selected_language()
        self._transcriber.transcribe_async(
            audio_path,
            language=lang_code,
            audio_duration=elapsed,
        )

    def _on_model_change(self, model_name: str):
        self._transcriber.change_model(model_name)

    # ──────────────────────────────────────────
    # STT 콜백 (별도 스레드 → UI 업데이트는 after로)
    # ──────────────────────────────────────────

    def _on_model_loading(self, model_name: str, is_cached: bool,
                          estimated: float, size_mb: float):
        self._loading_estimated = estimated
        self._loading_is_cached = is_cached

        def _update():
            if is_cached:
                title = f"💾  모델을 메모리에 불러오는 중 ({model_name})"
                sub   = (
                    f"로컬에 저장된 모델을 RAM에 올리는 중입니다 "
                    f"(다운로드 없음 · 예상 {int(estimated)}초)"
                )
                icon = "💾"
            else:
                title = f"⬇️  모델 최초 다운로드 + 로드 중 ({model_name})"
                sub   = (
                    f"최초 1회 다운로드 ({size_mb:.0f} MB) 후 RAM에 올립니다 "
                    f"· 이후 실행부터는 다운로드 없음 "
                    f"(예상 {int(estimated)}초, 인터넷 속도에 따라 다름)"
                )
                icon = "⬇️"

            self._show_loading_banner(title, sub, icon)
            self._rec_panel.set_status(
                f"{'RAM 로드' if is_cached else '다운로드 + 로드'} 중...", "#F39C12"
            )
        self.after(0, _update)

    def _on_loading_progress(self, elapsed: float, estimated: float, is_cached: bool):
        """0.5초마다 배너 갱신 (별도 스레드 → after로 안전하게)."""
        self.after(0, lambda: self._update_loading_banner(elapsed, estimated, is_cached))

    def _on_model_loaded(self, model_name: str, actual_elapsed: float):
        mins, secs = divmod(int(actual_elapsed), 60)
        time_str = f"{mins}분 {secs:02d}초" if mins > 0 else f"{secs}초"

        def _update():
            self._hide_loading_banner()
            self._rec_panel.set_status(
                f"✅  {model_name} 준비됨  (로드 시간: {time_str})", "#2ECC71"
            )
        self.after(0, _update)

    def _on_transcribe_start(self):
        def _update():
            self._rec_panel.set_status("변환 중...", "#F39C12")
            self._show_loading_banner(
                f"🔉  음성 변환 중 ({self._transcriber.current_model})",
                "변환 시간을 계산하는 중...",
                "🔉",
            )
            # 현재 변환 중인 세션의 상태를 in_progress로 저장
            if self._current_transcribing_session_id:
                self._storage.update_session(
                    self._current_transcribing_session_id,
                    transcription_status="in_progress",
                )
        self.after(0, _update)

    def _on_transcribe_progress(self, elapsed: float, estimated: float,
                                audio_duration: float):
        """0.5초마다 STT 배너 갱신"""
        def _update():
            # 서브 텍스트: 녹음 길이 정보 표시
            a_min, a_sec = divmod(int(audio_duration), 60)
            if a_min > 0:
                audio_str = f"녹음 길이: {a_min}분 {a_sec:02d}초"
            else:
                audio_str = f"녹음 길이: {a_sec}초"
            self._banner_sub_lbl.configure(
                text=f"{audio_str}  ·  Whisper {self._transcriber.current_model}"
            )
            self._update_loading_banner(elapsed, estimated, True)
        self.after(0, _update)

    def _on_transcribe_done(self, text: str, audio_path: str):
        def _update():
            self._hide_loading_banner()
            text_clean = text.strip()
            for session in self._storage.get_all_sessions():
                if session.audio_path == audio_path:
                    if text_clean:
                        # 정상 완료
                        self._storage.update_session(
                            session.session_id,
                            transcript=text_clean,
                            transcription_status="completed",
                            transcription_error="",
                        )
                        if self._selected_session_id == session.session_id:
                            self._transcript_panel.append_transcript(text_clean)
                        self._rec_panel.set_status("변환 완료 ✓", "#2ECC71")
                    else:
                        # Whisper 결과가 비어있음 → error로 처리
                        self._storage.update_session(
                            session.session_id,
                            transcription_status="error",
                            transcription_error="변환 결과가 비어있습니다. 무음 파일이거나 지원되지 않는 오디오 형식일 수 있습니다.",
                        )
                        if self._selected_session_id == session.session_id:
                            self._show_session_status(session)
                        self._rec_panel.set_status("변환 결과 없음 ⚠️", "#F39C12")
                    break
            self._refresh_sidebar()
        self.after(0, _update)

    def _on_stt_error(self, message: str):
        def _update():
            self._hide_loading_banner()
            self._rec_panel.set_status(f"오류: {message}", "#FF4757")
            # 현재 변환 세션을 error 상태로 저장
            if self._current_transcribing_session_id:
                self._storage.update_session(
                    self._current_transcribing_session_id,
                    transcription_status="error",
                    transcription_error=message,
                )
                self._refresh_sidebar()
                # 선택된 세션이 해당 세션이면 상태 화면 갱신
                session = self._storage.get_session(self._current_transcribing_session_id)
                if session and self._selected_session_id == session.session_id:
                    self._show_session_status(session)
            messagebox.showerror("STT 오류", message)
        self.after(0, _update)

    def _on_audio_level(self, rms: float):
        self.after(0, lambda: self._rec_panel.set_audio_level(rms))

    def _on_empty_recording(self):
        """녹음 종료 시 오디오 데이터가 없으면 호출됨."""
        def _update():
            # 빈 녹음 세션이 있으면 자동 삭제 (pending 상태인 경우에만)
            if self._selected_session_id:
                session = self._storage.get_session(self._selected_session_id)
                if session and session.transcription_status == "pending":
                    self._storage.delete_session(self._selected_session_id)
                    self._selected_session_id = None
                    self._transcript_panel.clear()
                    self._refresh_sidebar()
            self._rec_panel.set_status("오디오 데이터 없음 ⚠️", "#F39C12")
            messagebox.showwarning(
                "녹음 오류",
                "녹음에 오디오 데이터가 없습니다.\\n"
                "마이크 입력이 정상적으로 동작하는지 확인하거나\\n"
                "시스템 환경설정 > 개인정보 보호 > 마이크 권한을 확인해 주세요."
            )
        self.after(0, _update)

    # ──────────────────────────────────────────
    # 사이드바 세션 관리
    # ──────────────────────────────────────────

    def _refresh_sidebar(self):
        self._listbox.delete(0, "end")
        self._sessions_cache = self._storage.get_all_sessions()
        # 상태별 아이콘
        _status_icon = {
            "completed":   "📝",
            "pending":     "⏱️",
            "in_progress": "🔄",
            "interrupted": "⚠️",
            "error":       "❌",
        }
        for session in self._sessions_cache:
            icon = _status_icon.get(session.transcription_status, "📝")
            self._listbox.insert("end", f"  {icon}  {session.title}")
        self._apply_listbox_tags()

    def _apply_listbox_tags(self):
        """리스트박스 항목 색상 적용."""
        for i in range(self._listbox.size()):
            self._listbox.itemconfigure(
                i,
                bg=BG_SIDEBAR if i % 2 == 0 else "#151829",
                selectbackground=SEL_BG,
            )

    def _on_session_select(self, event=None):
        sel = self._listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx >= len(self._sessions_cache):
            return
        session = self._sessions_cache[idx]
        self._select_session(session.session_id)

    def _select_session(self, session_id: str):
        self._selected_session_id = session_id
        session = self._storage.get_session(session_id)
        if session is None:
            return
        # 리스트박스 선택 동기화
        for i, s in enumerate(self._sessions_cache):
            if s.session_id == session_id:
                self._listbox.selection_clear(0, "end")
                self._listbox.selection_set(i)
                break
        # 상태에 따라 패널 표시
        if session.transcription_status == "completed":
            self._transcript_panel.show_session(
                session_id=session.session_id,
                title=session.title,
                transcript=session.transcript,
                date=session.formatted_date(),
            )
        else:
            self._show_session_status(session)

    def _show_session_status(self, session):
        """STT 미완료 세션의 상태 화면 표시."""
        self._transcript_panel.show_status_screen(
            session_id=session.session_id,
            title=session.title,
            date=session.formatted_date(),
            status=session.transcription_status,
            duration_str=session.formatted_duration(),
            error_msg=session.transcription_error,
        )

    def _on_retry_transcription(self, session_id: str):
        """STT 재시도 핸들러."""
        if self._transcriber.is_transcribing:
            messagebox.showwarning(
                "변환 진행 중",
                "현재 다른 파일을 변환 중입니다.\n완료 후 다시 시도해 주세요.",
            )
            return
        session = self._storage.get_session(session_id)
        if session is None or not session.audio_path:
            return
        self._current_transcribing_session_id = session_id
        self._transcript_panel.show_transcribing(self._transcriber.current_model)
        lang_code = self._rec_panel.get_selected_language()
        self._transcriber.transcribe_async(
            session.audio_path,
            language=lang_code,
            audio_duration=session.duration,
        )

    def _fix_interrupted_sessions(self):
        """\uc571 \uc2dc\uc791 \uc2dc in_progress \uc0c1\ud0dc\ub97c interrupted\ub85c \ubcf4\uc815."""
        changed = False
        for session in self._storage.get_all_sessions():
            if session.transcription_status == "in_progress":
                self._storage.update_session(
                    session.session_id,
                    transcription_status="interrupted",
                )
                changed = True
        if changed:
            self._refresh_sidebar()

    def _delete_selected(self):
        if not self._selected_session_id:
            return
        session = self._storage.get_session(self._selected_session_id)
        if session is None:
            return
        if not messagebox.askyesno(
            "삭제 확인",
            f"'{session.title}'을(를) 삭제하시겠습니까?\n(녹음 파일은 유지됩니다)"
        ):
            return
        self._storage.delete_session(self._selected_session_id)
        self._transcript_panel.clear()
        self._selected_session_id = None
        self._refresh_sidebar()

    def _on_text_changed(self, session_id: str, title: str, text: str):
        self._storage.update_session(session_id, title=title, transcript=text)
        self._refresh_sidebar()
