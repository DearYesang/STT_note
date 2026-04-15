"""
core/storage.py
녹음 세션 메타데이터를 JSON으로 관리하는 모듈
"""

import json
import os
from datetime import datetime
from typing import Optional


METADATA_FILE = "recordings_index.json"


class RecordingSession:
    """녹음 세션 데이터 클래스."""

    # transcription_status 가능 값:
    #   "pending"     - 녹음 완료, STT 아직 시작 안 함
    #   "in_progress" - STT 실행 중 (앱 재시작 시 interrupted로 보정)
    #   "completed"   - STT 완료
    #   "interrupted" - 앱 종료로 중단됨
    #   "error"       - STT 중 오류 발생

    def __init__(
        self,
        session_id: str,
        audio_path: str,
        title: str = "",
        transcript: str = "",
        duration: float = 0.0,
        created_at: str = "",
        model_used: str = "",
        transcription_status: str = "pending",
        transcription_error: str = "",
    ):
        self.session_id = session_id
        self.audio_path = audio_path
        self.title = title or f"녹음 {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        self.transcript = transcript
        self.duration = duration
        self.created_at = created_at or datetime.now().isoformat()
        self.model_used = model_used
        self.transcription_status = transcription_status
        self.transcription_error = transcription_error

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "audio_path": self.audio_path,
            "title": self.title,
            "transcript": self.transcript,
            "duration": self.duration,
            "created_at": self.created_at,
            "model_used": self.model_used,
            "transcription_status": self.transcription_status,
            "transcription_error": self.transcription_error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RecordingSession":
        # 기존 JSON에 status 필드 없을 경우: transcript가 있으면 completed, 없으면 interrupted
        default_status = (
            "completed" if data.get("transcript", "").strip() else "interrupted"
        )
        return cls(
            session_id=data.get("session_id", ""),
            audio_path=data.get("audio_path", ""),
            title=data.get("title", ""),
            transcript=data.get("transcript", ""),
            duration=data.get("duration", 0.0),
            created_at=data.get("created_at", ""),
            model_used=data.get("model_used", ""),
            transcription_status=data.get("transcription_status", default_status),
            transcription_error=data.get("transcription_error", ""),
        )

    def formatted_date(self) -> str:
        """사람이 읽기 좋은 날짜 문자열."""
        try:
            dt = datetime.fromisoformat(self.created_at)
            return dt.strftime("%Y년 %m월 %d일 %H:%M")
        except Exception:
            return self.created_at

    def formatted_duration(self) -> str:
        """hh:mm:ss 형식의 길이 문자열."""
        total = int(self.duration)
        h, remainder = divmod(total, 3600)
        m, s = divmod(remainder, 60)
        if h > 0:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"



class StorageManager:
    """
    녹음 세션 CRUD 관리자.
    데이터는 data/ 폴더 내 JSON 파일에 저장됩니다.
    """

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self._metadata_path = os.path.join(data_dir, METADATA_FILE)
        os.makedirs(data_dir, exist_ok=True)
        self._sessions: list[RecordingSession] = self._load_all()

    # ──────────────────────────────────────────
    # CRUD
    # ──────────────────────────────────────────

    def add_session(self, session: RecordingSession):
        """새 세션 추가 후 저장."""
        self._sessions.insert(0, session)  # 최신순 정렬
        self._save_all()

    def update_session(self, session_id: str, **kwargs):
        """세션 필드 업데이트."""
        session = self.get_session(session_id)
        if session is None:
            return
        for key, value in kwargs.items():
            if hasattr(session, key):
                setattr(session, key, value)
        self._save_all()

    def delete_session(self, session_id: str):
        """세션 삭제 (파일은 유지)."""
        self._sessions = [
            s for s in self._sessions if s.session_id != session_id
        ]
        self._save_all()

    def get_session(self, session_id: str) -> Optional[RecordingSession]:
        """ID로 세션 조회."""
        for s in self._sessions:
            if s.session_id == session_id:
                return s
        return None

    def get_all_sessions(self) -> list[RecordingSession]:
        """전체 세션 목록 (최신순)."""
        return list(self._sessions)

    # ──────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────

    def _load_all(self) -> list[RecordingSession]:
        if not os.path.exists(self._metadata_path):
            return []
        try:
            with open(self._metadata_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return [RecordingSession.from_dict(d) for d in data]
        except Exception:
            return []

    def _save_all(self):
        with open(self._metadata_path, "w", encoding="utf-8") as f:
            json.dump(
                [s.to_dict() for s in self._sessions],
                f,
                ensure_ascii=False,
                indent=2,
            )
