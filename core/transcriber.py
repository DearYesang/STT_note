"""
core/transcriber.py
OpenAI Whisper를 이용한 한국어 STT 모듈
"""

import whisper
import threading
import time
import os
import torch
from typing import Callable


# 사용 가능한 모델 목록 (정확도 순)
AVAILABLE_MODELS = [
    "tiny",
    "base",
    "small",
    "medium",
    "large-v3-turbo",
    "large-v3",
]

# 모델별 캐시 파일 크기 (MB) — 다운로드 여부 판단용
MODEL_SIZES_MB: dict[str, float] = {
    "tiny":           39,
    "base":           74,
    "small":         244,
    "medium":        769,
    "large-v3-turbo": 809,
    "large-v3":     1550,
}

# 모델별 RAM 로드 예상 시간(초) — Apple Silicon 기준
# (Intel Mac은 약 1.5~2배, 첫 다운로드 시엔 별도 시간 추가)
MODEL_LOAD_ESTIMATES_SEC: dict[str, float] = {
    "tiny":           3,
    "base":           4,
    "small":          7,
    "medium":        14,
    "large-v3-turbo": 18,
    "large-v3":      30,
}

# 모델 · 디바이스별 실시간 처리 배율 (오디오 1초당 STT 처리 속도의 배수)
# estimated_sec = audio_duration_sec / rt_factor
TRANSCRIBE_RT_FACTOR: dict[str, dict[str, float]] = {
    "tiny":           {"cpu": 15.0, "mps": 35.0},
    "base":           {"cpu":  8.0, "mps": 20.0},
    "small":          {"cpu":  4.0, "mps": 12.0},
    "medium":         {"cpu":  2.0, "mps":  7.0},
    "large-v3-turbo": {"cpu":  1.5, "mps":  5.0},
    "large-v3":       {"cpu":  0.8, "mps":  3.0},
}

# Whisper 모델 캐시 기본 경로
_WHISPER_CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "whisper")


def _model_cache_path(model_name: str) -> str:
    """모델 캐시 .pt 파일 경로 반환."""
    # openai-whisper는 모델명 → 파일명 매핑을 내부에서 처리
    # 실제 파일명 패턴: large-v3-turbo.pt 또는 large-v3.pt 등
    return os.path.join(_WHISPER_CACHE_DIR, f"{model_name}.pt")


def is_model_cached(model_name: str) -> bool:
    """모델이 로컬에 캐시되어 있는지 확인."""
    return os.path.exists(_model_cache_path(model_name))


class Transcriber:
    """
    Whisper 기반 한국어 음성 인식 클래스
    - 비동기 변환 (GUI 블로킹 방지)
    - 모델 캐싱 (한 번 로드 후 재사용)
    - 실시간 로딩 진행 상태 콜백 지원
    """

    def __init__(self, model_name: str = "large-v3-turbo"):
        self._model_name = model_name
        self._model = None
        self._model_lock = threading.Lock()
        self._is_loading = False
        self._is_transcribing = False
        self._load_cancel       = threading.Event()  # 모델 로드 타이머 종료용
        self._transcribe_cancel = threading.Event()  # STT 타이머 종료용
        self._transcribe_device = "cpu"              # 로드 시 실제 디바이스 기록

        # ── 콜백 함수들 ──────────────────────────────────────
        # 로딩 시작: (model_name, is_cached, estimated_total_sec, size_mb)
        self.on_model_loading: Callable[[str, bool, float, float], None] | None = None
        # 로딩 진행: (elapsed_sec, estimated_total_sec, is_cached)
        self.on_loading_progress: Callable[[float, float, bool], None] | None = None
        # 로딩 완료: (model_name, actual_elapsed_sec)
        self.on_model_loaded: Callable[[str, float], None] | None = None

        self.on_transcribe_start: Callable | None = None
        # STT 진행: (elapsed_sec, estimated_sec, audio_duration_sec)
        self.on_transcribe_progress: Callable[[float, float, float], None] | None = None
        self.on_transcribe_done: Callable[[str, str], None] | None = None
        self.on_error: Callable[[str], None] | None = None

    # ──────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────

    def preload_model(self):
        """백그라운드에서 모델 미리 로드."""
        thread = threading.Thread(target=self._load_model, daemon=True)
        thread.start()

    def transcribe_async(self, audio_path: str, language: str = "auto",
                         audio_duration: float = 0.0):
        """
        오디오 파일을 비동기로 STT 변환.
        audio_duration: 녹음 길이(초) — 변환 시간 예측에 사용.
        완료되면 on_transcribe_done(text, audio_path) 호출.
        """
        if self._is_transcribing:
            return
        thread = threading.Thread(
            target=self._transcribe_worker,
            args=(audio_path, language, audio_duration),
            daemon=True,
        )
        thread.start()

    def change_model(self, model_name: str):
        """모델 변경 (다음 변환부터 적용)."""
        if model_name not in AVAILABLE_MODELS:
            raise ValueError(f"지원하지 않는 모델: {model_name}")
        with self._model_lock:
            self._model_name = model_name
            self._model = None  # 모델 재로드 유도

    @property
    def current_model(self) -> str:
        return self._model_name

    @property
    def is_transcribing(self) -> bool:
        return self._is_transcribing

    # ──────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────

    def _load_model(self):
        """Whisper 모델 로드 (최초 1회, 이후 메모리 캐시)."""
        with self._model_lock:
            if self._model is not None:
                return
            self._is_loading = True
            model_name = self._model_name

        cached      = is_model_cached(model_name)
        estimated   = MODEL_LOAD_ESTIMATES_MB_sec(model_name, cached)
        size_mb     = MODEL_SIZES_MB.get(model_name, 0)

        if self.on_model_loading:
            self.on_model_loading(model_name, cached, estimated, size_mb)

        # 진행 타이머 스레드 시작
        self._load_cancel.clear()
        start_time = time.time()
        timer_thread = threading.Thread(
            target=self._progress_timer,
            args=(start_time, estimated, cached),
            daemon=True,
        )
        timer_thread.start()

        try:
            # ⚠️ openai-whisper는 백그라운드 스레드에서 MPS(Metal GPU)를 사용하면
            # macOS Tkinter(CoreGraphics)와 deadlock이 발생합니다.
            # 안정성을 위해 항상 CPU를 사용합니다.
            device = "cpu"
            if torch.backends.mps.is_available():
                print("[INFO] MPS 사용 가능하지만 openai-whisper threading 호환성 문제로 CPU 모드 사용")
            self._transcribe_device = device

            model = whisper.load_model(model_name, device=device)
            actual_elapsed = time.time() - start_time

            with self._model_lock:
                self._model = model
                self._is_loading = False

            self._load_cancel.set()   # 진행 타이머 종료
            if self.on_model_loaded:
                self.on_model_loaded(model_name, actual_elapsed)

        except Exception as e:
            self._is_loading = False
            self._load_cancel.set()
            if self.on_error:
                self.on_error(f"모델 로드 실패: {e}")

    def _progress_timer(self, start: float, estimated: float, is_cached: bool):
        """0.5초마다 경과/남은 시간을 on_loading_progress로 보고."""
        while not self._load_cancel.wait(timeout=0.5):
            elapsed = time.time() - start
            if self.on_loading_progress:
                self.on_loading_progress(elapsed, estimated, is_cached)

    def _transcribe_worker(self, audio_path: str, language: str,
                           audio_duration: float = 0.0):
        """Whisper STT 실행 (별도 스레드)."""
        if not os.path.exists(audio_path):
            if self.on_error:
                self.on_error(f"파일을 찾을 수 없습니다: {audio_path}")
            return

        # ── 오디오 파일 유효성 검사 ─────────────────────────────
        try:
            import soundfile as sf
            with sf.SoundFile(audio_path) as f:
                n_frames = len(f)
                duration_secs = n_frames / f.samplerate if f.samplerate > 0 else 0
            if n_frames == 0:
                if self.on_error:
                    self.on_error(
                        "녹음 파일에 오디오 데이터가 없습니다.\n"
                        "파일이 생성되었으나 오디오가 기록되지 않았습니다 (녹음 시간이 너무 짧았거나 마이크 입력 오류).\n"
                        "다시 녹음해 주세요."
                    )
                return
            if duration_secs < 0.5:
                if self.on_error:
                    self.on_error(
                        f"녹음 파일이 너무 짧습니다 ({duration_secs:.2f}초).\n"
                        "최소 0.5초 이상 녹음해야 변환이 가능합니다."
                    )
                return
        except Exception as e:
            if self.on_error:
                self.on_error(f"오디오 파일을 읽을 수 없습니다: {e}")
            return

        self._is_transcribing = True

        if self.on_transcribe_start:
            self.on_transcribe_start()

        # STT 진행 타이머 시작 (audio_duration이 있을 때만)
        estimated = estimate_transcribe_sec(
            audio_duration, self._model_name, self._transcribe_device
        )
        self._transcribe_cancel.clear()
        stt_start = time.time()
        if audio_duration > 0 and self.on_transcribe_progress:
            timer_t = threading.Thread(
                target=self._transcribe_progress_timer,
                args=(stt_start, estimated, audio_duration),
                daemon=True,
            )
            timer_t.start()

        try:
            # 모델이 없으면 로드
            with self._model_lock:
                model = self._model

            if model is None:
                self._load_model()
                with self._model_lock:
                    model = self._model

            if model is None:
                raise RuntimeError("모델 로드에 실패했습니다.")

            kwargs = {
                "task": "transcribe",
                "fp16": False,         # macOS CPU 호환
                "verbose": False,
                # 환각(반복) 현상 방지 파라미터
                "condition_on_previous_text": False,
                "compression_ratio_threshold": 2.4,
                "logprob_threshold": -1.0,
                "no_speech_threshold": 0.6,
            }
            if language != "auto":
                kwargs["language"] = language

            result = model.transcribe(audio_path, **kwargs)
            text = result["text"].strip()

            if self.on_transcribe_done:
                self.on_transcribe_done(text, audio_path)

        except Exception as e:
            if self.on_error:
                self.on_error(f"STT 오류: {e}")
        finally:
            self._transcribe_cancel.set()   # 진행 타이머 종료
            self._is_transcribing = False

    def _transcribe_progress_timer(
        self, start: float, estimated: float, audio_duration: float
    ):
        """0.5초마다 STT 진행률을 on_transcribe_progress로 보고."""
        while not self._transcribe_cancel.wait(timeout=0.5):
            elapsed = time.time() - start
            if self.on_transcribe_progress:
                self.on_transcribe_progress(elapsed, estimated, audio_duration)


# ──────────────────────────────────────────────────────────
# 헬퍼
# ──────────────────────────────────────────────────────────

def estimate_transcribe_sec(
    audio_duration: float, model_name: str, device: str = "cpu"
) -> float:
    """
    STT 예상 소요 시간(초) 반환.
    audio_duration: 녹음 길이(초)
    """
    if audio_duration <= 0:
        return 0.0
    dev_key = "mps" if device == "mps" else "cpu"
    factors = TRANSCRIBE_RT_FACTOR.get(model_name, {"cpu": 1.0, "mps": 2.0})
    rt_factor = factors.get(dev_key, 1.0)
    return max(audio_duration / rt_factor, 1.0)


def MODEL_LOAD_ESTIMATES_MB_sec(model_name: str, is_cached: bool) -> float:
    """
    예상 소요 시간(초) 반환.
    캐시 미존재 시 다운로드 시간(~10Mbps 기준) 추가.
    """
    load_sec  = MODEL_LOAD_ESTIMATES_SEC.get(model_name, 15)
    if not is_cached:
        size_mb   = MODEL_SIZES_MB.get(model_name, 500)
        # 평균 다운로드 속도 10 MB/s 가정
        dl_sec = size_mb / 10.0
        return load_sec + dl_sec
    return load_sec
