"""
ui/transcript_panel.py
STT 변환 결과 텍스트 패널 — 표시, 편집, 내보내기
"""

import tkinter as tk
from tkinter import filedialog, messagebox
from datetime import datetime
from typing import Callable


# ── 색상 팔레트 ─────────────────────────────────────────
BG_DARK    = "#0F1117"
BG_CARD    = "#1A1D2E"
BG_SURFACE = "#252840"
ACCENT     = "#7C6AFA"
TEXT_PRI   = "#F0F0F8"
TEXT_SEC   = "#9899BD"
TEXT_DIM   = "#5A5B7A"
GREEN_OK   = "#2ECC71"
RED_REC    = "#FF4757"


class TranscriptPanel(tk.Frame):
    """
    변환 결과 패널
    - 한국어 텍스트 표시 (편집 가능)
    - .txt 파일 내보내기
    - 클립보드 복사
    """

    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg=BG_CARD, **kwargs)
        self._current_session_id: str | None = None
        self.on_text_changed: Callable[[str, str, str], None] | None = None  # 텍스트 수정 콜백
        self.on_retry: Callable[[str], None] | None = None  # 변환 재시도 콜백 (session_id)
        self._build_ui()

    # ──────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────

    def show_session(self, session_id: str, title: str, transcript: str, date: str):
        """선택된 세션의 내용을 표시."""
        self._current_session_id = session_id
        self._title_var.set(title)
        self._date_label.configure(text=date)

        self._status_overlay_hide()
        self._text_box.configure(state="normal")
        self._text_box.delete("1.0", "end")
        if transcript:
            self._text_box.insert("1.0", transcript)
        else:
            self._text_box.insert("1.0", "")
        self._char_count_update()

    def show_status_screen(
        self,
        session_id: str,
        title: str,
        date: str,
        status: str,
        duration_str: str = "",
        error_msg: str = "",
    ):
        """
        STT가 완료되지 않은 세션의 상태 화면 표시.
        status: 'pending' | 'in_progress' | 'interrupted' | 'error'
        """
        self._current_session_id = session_id
        self._title_var.set(title)
        self._date_label.configure(text=date)

        self._text_box.configure(state="normal")
        self._text_box.delete("1.0", "end")
        self._text_box.configure(state="disabled")

        # 상태별 정보 구성
        if status == "in_progress":
            icon = "🔄"
            heading = "음성 변환이 진행 중입니다"
            detail = "백그라운드에서 STT 변환이 실행되고 있습니다.\n완료되면 자동으로 텍스트가 표시됩니다."
            btn_text = None
            color = "#F39C12"
        elif status == "interrupted":
            icon = "⚠️"
            heading = "변환이 중단되었습니다"
            detail = (
                f"앱이 종료되어 STT 변환이 완료되지 않았습니다."
                + (f"\n\n녹음 길이: {duration_str}" if duration_str else "")
            )
            btn_text = "🔁  변환 다시 시작"
            color = "#F39C12"
        elif status == "error":
            icon = "❌"
            heading = "변환 중 오류가 발생했습니다"
            detail = error_msg or "알 수 없는 오류가 발생했습니다."
            btn_text = "🔁  다시 시도"
            color = RED_REC
        else:  # pending
            icon = "⏱️"
            heading = "변환 대기 중"
            detail = (
                "이 녹음은 아직 텍스트로 변환되지 않았습니다."
                + (f"\n\n녹음 길이: {duration_str}" if duration_str else "")
            )
            btn_text = "▶  지금 변환 시작"
            color = ACCENT

        self._status_overlay_show(icon, heading, detail, btn_text, color, session_id)

    def show_transcribing(self, model_name: str = ""):
        """STT 변환 중 상태 표시."""
        self._status_overlay_hide()
        self._text_box.configure(state="normal")
        self._text_box.delete("1.0", "end")
        indicator = "⏳  변환 중입니다"
        if model_name:
            indicator += f" (Whisper {model_name})"
        indicator += "...\n\n모델을 처음 사용하는 경우 다운로드에 시간이 걸릴 수 있습니다."
        self._text_box.insert("1.0", indicator)
        self._text_box.configure(state="disabled")

    def append_transcript(self, text: str):
        """변환 완료된 텍스트 설정."""
        self._status_overlay_hide()
        self._text_box.configure(state="normal")
        self._text_box.delete("1.0", "end")
        self._text_box.insert("1.0", text)
        self._char_count_update()

    def get_text(self) -> str:
        return self._text_box.get("1.0", "end-1c")

    def clear(self):
        self._current_session_id = None
        self._title_var.set("")
        self._date_label.configure(text="")
        self._status_overlay_hide()
        self._text_box.configure(state="normal")
        self._text_box.delete("1.0", "end")
        self._char_count_label.configure(text="0자")


    # ──────────────────────────────────────────
    # UI 구성
    # ──────────────────────────────────────────

    def _build_ui(self):
        self.configure(padx=28, pady=20)

        # ── 헤더 행 ──
        header = tk.Frame(self, bg=BG_CARD)
        header.pack(fill="x", pady=(0, 8))

        # 제목 (수정 가능)
        self._title_var = tk.StringVar(value="")
        title_entry = tk.Entry(
            header,
            textvariable=self._title_var,
            font=("SF Pro Display", 16, "bold"),
            bg=BG_CARD,
            fg=TEXT_PRI,
            insertbackground=ACCENT,
            relief="flat",
            bd=0,
        )
        title_entry.pack(side="left", fill="x", expand=True)
        title_entry.bind("<FocusOut>", self._on_title_change)

        # 날짜
        self._date_label = tk.Label(
            header,
            text="",
            font=("SF Pro Text", 11),
            bg=BG_CARD,
            fg=TEXT_DIM,
        )
        self._date_label.pack(side="right")

        # ── 구분선 ──
        sep = tk.Frame(self, bg=BG_SURFACE, height=1)
        sep.pack(fill="x", pady=(0, 14))

        # ── 텍스트 박스 ──
        text_frame = tk.Frame(self, bg=BG_CARD)
        text_frame.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(text_frame, bg=BG_SURFACE, troughcolor=BG_DARK)
        scrollbar.pack(side="right", fill="y")

        self._text_box = tk.Text(
            text_frame,
            font=("Apple SD Gothic Neo", 14),
            bg=BG_DARK,
            fg=TEXT_PRI,
            insertbackground=ACCENT,
            relief="flat",
            padx=16,
            pady=16,
            wrap="word",
            spacing1=4,
            spacing3=4,
            selectbackground=ACCENT,
            selectforeground=TEXT_PRI,
            yscrollcommand=scrollbar.set,
        )
        self._text_box.pack(side="left", fill="both", expand=True)
        scrollbar.configure(command=self._text_box.yview)
        self._text_box.bind("<KeyRelease>", lambda e: self._char_count_update())

        # ── 상태 오버레이 (텍스트 박스 위에 갹쳐져 표시) ──
        self._overlay_frame = tk.Frame(text_frame, bg=BG_DARK)
        # 오버레이 내부 위젯들은 _status_overlay_show에서 동적 생성

        # ── 하단 툴바 ──
        toolbar = tk.Frame(self, bg=BG_CARD)
        toolbar.pack(fill="x", pady=(12, 0))

        self._char_count_label = tk.Label(
            toolbar,
            text="0자",
            font=("SF Pro Text", 11),
            bg=BG_CARD,
            fg=TEXT_DIM,
        )
        self._char_count_label.pack(side="left")

        # 내보내기 버튼
        export_btn = tk.Button(
            toolbar,
            text="📄  텍스트 내보내기",
            font=("SF Pro Text", 12),
            bg=BG_SURFACE,
            fg=TEXT_PRI,
            activebackground=ACCENT,
            activeforeground=TEXT_PRI,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=6,
            bd=0,
            command=self._export_txt,
        )
        export_btn.pack(side="right", padx=(8, 0))

        # 복사 버튼
        copy_btn = tk.Button(
            toolbar,
            text="📋  복사",
            font=("SF Pro Text", 12),
            bg=BG_SURFACE,
            fg=TEXT_PRI,
            activebackground=ACCENT,
            activeforeground=TEXT_PRI,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=6,
            bd=0,
            command=self._copy_to_clipboard,
        )
        copy_btn.pack(side="right", padx=(8, 0))

    # ──────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────

    def _char_count_update(self):
        text = self._text_box.get("1.0", "end-1c")
        count = len(text.replace(" ", "").replace("\n", ""))
        self._char_count_label.configure(text=f"{count:,}자")

    def _on_title_change(self, event=None):
        if self._current_session_id and self.on_text_changed:
            self.on_text_changed(
                self._current_session_id,
                self._title_var.get(),
                self.get_text(),
            )

    def _export_txt(self):
        text = self.get_text()
        if not text.strip():
            messagebox.showwarning("내보내기", "내보낼 텍스트가 없습니다.")
            return
        title = self._title_var.get() or "녹음_변환"
        filename = f"{title}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("텍스트 파일", "*.txt"), ("모든 파일", "*.*")],
            initialfile=filename,
            title="텍스트 파일 저장",
        )
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            messagebox.showinfo("저장 완료", f"저장됨:\n{path}")

    def _copy_to_clipboard(self):
        text = self.get_text()
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("복사 완료", "텍스트가 클립보드에 복사되었습니다.")

    def _status_overlay_show(
        self,
        icon: str,
        heading: str,
        detail: str,
        btn_text: str | None,
        color: str,
        session_id: str,
    ):
        """\ud14d\uc2a4\ud2b8 \ubc15\uc2a4 \uc704\uc5d0 \uc0c1\ud0dc \uc624\ubc84\ub808\uc774\ub97c \ud45c\uc2dc."""
        # \uc774\uc804 \uc704\uc82f \uc815\ub9ac
        for w in self._overlay_frame.winfo_children():
            w.destroy()

        inner = tk.Frame(self._overlay_frame, bg=BG_DARK)
        inner.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            inner, text=icon,
            font=("SF Pro Text", 40),
            bg=BG_DARK, fg=color,
        ).pack(pady=(0, 12))

        tk.Label(
            inner, text=heading,
            font=("SF Pro Display", 16, "bold"),
            bg=BG_DARK, fg=TEXT_PRI,
        ).pack()

        tk.Label(
            inner, text=detail,
            font=("SF Pro Text", 12),
            bg=BG_DARK, fg=TEXT_SEC,
            justify="center",
            wraplength=380,
        ).pack(pady=(8, 0))

        if btn_text:
            tk.Button(
                inner,
                text=btn_text,
                font=("SF Pro Text", 13, "bold"),
                bg=color,
                fg="#FFFFFF",
                activebackground=ACCENT,
                activeforeground="#FFFFFF",
                relief="flat",
                cursor="hand2",
                padx=24,
                pady=10,
                bd=0,
                command=lambda: self._on_retry_click(session_id),
            ).pack(pady=(20, 0))

        self._overlay_frame.place(x=0, y=0, relwidth=1.0, relheight=1.0)

    def _status_overlay_hide(self):
        """\uc0c1\ud0dc \uc624\ubc84\ub808\uc774 \uc228\uae40."""
        self._overlay_frame.place_forget()

    def _on_retry_click(self, session_id: str):
        if self.on_retry:
            self.on_retry(session_id)
