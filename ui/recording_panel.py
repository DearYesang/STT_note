"""
ui/recording_panel.py
녹음 컨트롤 패널 — 마이크 버튼, 타이머, 파형 시각화
"""

import tkinter as tk
from tkinter import ttk
import time
import math
from typing import Callable


# ── 색상 팔레트 ────────────────────────────────────────
BG_DARK     = "#0F1117"
BG_CARD     = "#1A1D2E"
BG_SURFACE  = "#252840"
ACCENT      = "#7C6AFA"       # 보라 계열
ACCENT_GLOW = "#5B4FD4"
RED_REC     = "#FF4757"
RED_GLOW    = "#C0392B"
GREEN_OK    = "#2ECC71"
TEXT_PRI    = "#F0F0F8"
TEXT_SEC    = "#9899BD"
TEXT_DIM    = "#5A5B7A"


class WaveformCanvas(tk.Canvas):
    """실시간 오디오 파형 시각화 위젯."""

    BAR_COUNT = 40
    BAR_WIDTH = 4
    BAR_GAP   = 3
    MAX_HEIGHT = 48

    def __init__(self, parent, **kwargs):
        total_w = self.BAR_COUNT * (self.BAR_WIDTH + self.BAR_GAP)
        super().__init__(
            parent,
            width=total_w,
            height=self.MAX_HEIGHT * 2 + 4,
            bg=BG_CARD,
            highlightthickness=0,
            **kwargs,
        )
        self._levels: list[float] = [0.0] * self.BAR_COUNT
        self._target: float = 0.0
        self._animating = False
        self._idle_phase: float = 0.0

    def set_level(self, rms: float):
        """오디오 RMS 레벨 업데이트 (0.0 ~ 1.0)."""
        self._target = min(rms * 8, 1.0)

    def start_animation(self):
        self._animating = True
        self._animate()

    def stop_animation(self):
        self._animating = False
        self._levels = [0.0] * self.BAR_COUNT
        self._idle_phase = 0.0
        self._draw()

    def idle_animation(self):
        """대기 중 잔잔한 웨이브."""
        self._animating = True
        self._animate_idle()

    # ── 내부 ──────────────────────────────────────────

    def _animate(self):
        if not self._animating:
            return
        # 레벨 목록 시프트 + 부드러운 감쇠
        self._levels.pop(0)
        noise = self._target * (0.8 + 0.4 * __import__("random").random())
        self._levels.append(noise)
        self._target *= 0.88
        self._draw()
        self.after(40, self._animate)

    def _animate_idle(self):
        if not self._animating:
            return
        self._idle_phase += 0.15
        import math
        for i in range(self.BAR_COUNT):
            val = (math.sin(self._idle_phase + i * 0.4) + 1) / 2 * 0.12
            self._levels[i] = val
        self._draw()
        self.after(50, self._animate_idle)

    def _draw(self):
        self.delete("all")
        cx = self.winfo_width() / 2 if self.winfo_width() > 1 else \
             self.BAR_COUNT * (self.BAR_WIDTH + self.BAR_GAP) / 2
        cy = self.winfo_height() / 2 if self.winfo_height() > 1 else \
             self.MAX_HEIGHT + 2
        total_w = self.BAR_COUNT * (self.BAR_WIDTH + self.BAR_GAP)
        start_x = cx - total_w / 2

        for i, level in enumerate(self._levels):
            h = max(3, level * self.MAX_HEIGHT)
            x = start_x + i * (self.BAR_WIDTH + self.BAR_GAP)
            # 그라데이션 색상 (레벨에 따라)
            intensity = int(level * 255)
            r = min(255, 124 + intensity // 2)
            g = min(255, 106 - intensity // 4)
            b = min(255, 250)
            color = f"#{r:02x}{g:02x}{b:02x}"
            self.create_rectangle(
                x, cy - h, x + self.BAR_WIDTH, cy + h,
                fill=color, outline="", tags="bar"
            )


class RecordingPanel(tk.Frame):
    """
    녹음 컨트롤 패널
    - 녹음 시작/일시정지/중지 버튼
    - 타이머 표시
    - 파형 시각화
    - 모델 선택
    콜백: on_start, on_pause, on_resume, on_stop, on_model_change
    """

    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg=BG_CARD, **kwargs)

        # 상태
        self._state = "idle"   # idle | recording | paused
        self._timer_after_id = None
        self._elapsed = 0.0
        self._timer_start = 0.0

        # 콜백
        self.on_start:        Callable[[], None] | None = None
        self.on_pause:        Callable[[], None] | None = None
        self.on_resume:       Callable[[], None] | None = None
        self.on_stop:         Callable[[float], None] | None = None
        self.on_model_change: Callable[[str], None] | None = None

        self._build_ui()

    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        self.configure(pady=24, padx=32)

        # ── 헤더 ──
        header = tk.Frame(self, bg=BG_CARD)
        header.pack(fill="x", pady=(0, 20))
        tk.Label(
            header, text="🎙  새 녹음",
            font=("SF Pro Display", 18, "bold"),
            bg=BG_CARD, fg=TEXT_PRI,
        ).pack(side="left")

        # 언어 선택
        lang_frame = tk.Frame(header, bg=BG_CARD)
        lang_frame.pack(side="right", padx=16)
        tk.Label(
            lang_frame, text="언어",
            font=("SF Pro Text", 11),
            bg=BG_CARD, fg=TEXT_SEC,
        ).pack(side="left", padx=(0, 6))

        self._language_var = tk.StringVar(value="자동 감지")
        lang_menu = ttk.Combobox(
            lang_frame,
            textvariable=self._language_var,
            values=["자동 감지", "한국어", "영어"],
            state="readonly",
            width=10,
            font=("SF Pro Text", 11),
        )
        lang_menu.pack(side="left")

        # 모델 선택
        model_frame = tk.Frame(header, bg=BG_CARD)
        model_frame.pack(side="right", padx=4)
        tk.Label(
            model_frame, text="모델",
            font=("SF Pro Text", 11),
            bg=BG_CARD, fg=TEXT_SEC,
        ).pack(side="left", padx=(0, 6))

        self._model_var = tk.StringVar(value="large-v3-turbo")
        model_menu = ttk.Combobox(
            model_frame,
            textvariable=self._model_var,
            values=["tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"],
            state="readonly",
            width=14,
            font=("SF Pro Text", 11),
        )
        model_menu.pack(side="left")
        model_menu.bind("<<ComboboxSelected>>", self._on_model_changed)

        # ── 파형 ──
        self._waveform = WaveformCanvas(self)
        self._waveform.pack(pady=(0, 20))
        self._waveform.idle_animation()

        # ── 타이머 ──
        self._timer_label = tk.Label(
            self,
            text="00:00",
            font=("SF Mono", 48, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRI,
        )
        self._timer_label.pack(pady=(0, 4))

        self._status_label = tk.Label(
            self,
            text="녹음 준비됨",
            font=("SF Pro Text", 12),
            bg=BG_CARD,
            fg=TEXT_SEC,
        )
        self._status_label.pack(pady=(0, 24))

        # ── 버튼 행 ──
        btn_row = tk.Frame(self, bg=BG_CARD)
        btn_row.pack()

        self._rec_btn = self._make_circle_btn(
            btn_row, "●", RED_REC, RED_GLOW, 64, self._toggle_recording
        )
        self._rec_btn.pack(side="left", padx=16)

        self._pause_btn = self._make_circle_btn(
            btn_row, "⏸", BG_SURFACE, ACCENT, 48, self._toggle_pause
        )
        self._pause_btn.pack(side="left", padx=8)
        self._pause_btn.configure(state="disabled")

        self._stop_btn = self._make_circle_btn(
            btn_row, "■", BG_SURFACE, TEXT_SEC, 48, self._stop_recording
        )
        self._stop_btn.pack(side="left", padx=8)
        self._stop_btn.configure(state="disabled")

    # ──────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────

    def set_audio_level(self, rms: float):
        """오디오 입력 레벨을 파형에 반영."""
        self._waveform.set_level(rms)

    def set_status(self, message: str, color: str = TEXT_SEC):
        self._status_label.configure(text=message, fg=color)

    def get_selected_language(self) -> str:
        """선택된 언어 코드를 Whisper 언어 코드로 변환하여 반환."""
        lang_map = {
            "자동 감지": "auto",
            "한국어": "ko",
            "영어": "en",
        }
        return lang_map.get(self._language_var.get(), "auto")

    # ──────────────────────────────────────────
    # 버튼 동작
    # ──────────────────────────────────────────

    def _toggle_recording(self):
        if self._state == "idle":
            # 녹음 시작
            self._state = "recording"
            self._elapsed = 0.0
            self._timer_start = time.time()
            self._rec_btn.configure(bg=RED_GLOW, text="●")
            self._pause_btn.configure(state="normal")
            self._stop_btn.configure(state="normal")
            self._status_label.configure(text="녹음 중...", fg=RED_REC)

            # 파형 전환
            self._waveform._animating = False
            self._waveform.start_animation()
            self._start_timer()
            if self.on_start:
                self.on_start()

    def _toggle_pause(self):
        if self._state == "recording":
            # 일시정지
            self._state = "paused"
            self._elapsed += time.time() - self._timer_start
            self._stop_timer()
            self._pause_btn.configure(text="▶")
            self._status_label.configure(text="일시정지", fg=ACCENT)
            self._waveform._animating = False
            self._waveform.idle_animation()
            if self.on_pause:
                self.on_pause()
        elif self._state == "paused":
            # 재개
            self._state = "recording"
            self._timer_start = time.time()
            self._start_timer()
            self._pause_btn.configure(text="⏸")
            self._status_label.configure(text="녹음 중...", fg=RED_REC)
            self._waveform._animating = False
            self._waveform.start_animation()
            if self.on_resume:
                self.on_resume()

    def _stop_recording(self):
        if self._state in ("recording", "paused"):
            if self._state == "recording":
                self._elapsed += time.time() - self._timer_start
            self._state = "idle"
            self._stop_timer()
            self._rec_btn.configure(bg=RED_REC)
            self._pause_btn.configure(state="disabled", text="⏸")
            self._stop_btn.configure(state="disabled")
            self._status_label.configure(text="녹음 완료 — 변환 중...", fg=GREEN_OK)
            self._timer_label.configure(text="00:00")
            self._waveform._animating = False
            self._waveform.stop_animation()
            self._waveform.idle_animation()
            if self.on_stop:
                self.on_stop(self._elapsed)

    def _on_model_changed(self, event=None):
        model = self._model_var.get()
        if self.on_model_change:
            self.on_model_change(model)

    # ──────────────────────────────────────────
    # 타이머
    # ──────────────────────────────────────────

    def _start_timer(self):
        self._tick()

    def _tick(self):
        if self._state != "recording":
            return
        total = self._elapsed + (time.time() - self._timer_start)
        h = int(total // 3600)
        m = int((total % 3600) // 60)
        s = int(total % 60)
        if h > 0:
            self._timer_label.configure(text=f"{h:02d}:{m:02d}:{s:02d}")
        else:
            self._timer_label.configure(text=f"{m:02d}:{s:02d}")
        self._timer_after_id = self.after(500, self._tick)

    def _stop_timer(self):
        if self._timer_after_id:
            self.after_cancel(self._timer_after_id)
            self._timer_after_id = None

    # ──────────────────────────────────────────
    # 헬퍼
    # ──────────────────────────────────────────

    def _make_circle_btn(
        self, parent, text, bg, fg, size, command
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            font=("SF Pro Text", size // 4 + 6, "bold"),
            bg=bg,
            fg=fg,
            activebackground=ACCENT_GLOW,
            activeforeground=TEXT_PRI,
            relief="flat",
            cursor="hand2",
            command=command,
            width=3,
            height=1,
            bd=0,
            padx=10,
            pady=6,
        )
        return btn
