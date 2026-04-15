"""
core/recorder.py
sounddevice를 이용한 무제한 오디오 녹음 모듈
"""
from __future__ import annotations

import sounddevice as sd
import soundfile as sf
import numpy as np
import threading
import time
import os
import queue
from datetime import datetime
from typing import Callable


class AudioRecorder:
    """
    실시간 오디오 녹음기
    - 실시간 파일 스트리밍 (RAM 누수 방지)
    - 일시정지 / 재개 / 중지
    - WAV 파일로 저장
    """

    SAMPLE_RATE = 16000   # Whisper 최적 샘플레이트
    CHANNELS = 1          # 모노 (STT에 충분)
    CHUNK_SIZE = 1024     # 버퍼 청크 크기

    def __init__(self, save_dir: str):
        self.save_dir = save_dir
        os.makedirs(save_dir, exist_ok=True)

        self._q: queue.Queue = queue.Queue()
        self._is_recording = False
        self._is_paused = False
        self._start_time: float | None = None
        self._pause_start: float | None = None
        self._paused_duration: float = 0.0
        
        self._stream: sd.InputStream | None = None
        self._file: sf.SoundFile | None = None
        self._write_thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._frames_written: int = 0  # 기록된 오디오 프레임 수 (빈 녹음 감지용)

        # 콜백: 오디오 레벨 모니터링용 (파형 시각화)
        self.on_audio_level: Callable[[float], None] | None = None
        # 콜백: 빈 녹음 발견 시 호출
        self.on_empty_recording: Callable[[], None] | None = None

    # ──────────────────────────────────────────
    # 공개 메서드
    # ──────────────────────────────────────────

    def start(self) -> str:
        """녹음 시작. 저장될 파일 경로 반환."""
        if self._is_recording:
            return ""

        # 남은 큐 비우기
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

        self._is_recording = True
        self._is_paused = False
        self._paused_duration = 0.0
        self._frames_written = 0
        self._start_time = time.time()

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._current_filepath = os.path.join(
            self.save_dir, f"recording_{timestamp}.wav"
        )

        # 쓰기용 SoundFile 오픈
        self._file = sf.SoundFile(
            self._current_filepath,
            mode='w',
            samplerate=self.SAMPLE_RATE,
            channels=self.CHANNELS,
            subtype='PCM_16'
        )

        # 디스크 쓰기 데몬 스레드 시작
        self._write_thread = threading.Thread(target=self._file_writer, daemon=True)
        self._write_thread.start()

        self._stream = sd.InputStream(
            samplerate=self.SAMPLE_RATE,
            channels=self.CHANNELS,
            dtype="float32",
            blocksize=self.CHUNK_SIZE,
            callback=self._audio_callback,
        )
        self._stream.start()
        return self._current_filepath

    def pause(self):
        """녹음 일시정지."""
        if self._is_recording and not self._is_paused:
            self._is_paused = True
            self._pause_start = time.time()

    def resume(self):
        """녹음 재개."""
        if self._is_recording and self._is_paused:
            if self._pause_start:
                self._paused_duration += time.time() - self._pause_start
            self._is_paused = False
            self._pause_start = None

    def stop(self) -> str:
        """
        녹음 중지 후 WAV 파일 저장.
        저장된 파일 경로 반환.
        """
        if not self._is_recording:
            return ""

        self._is_recording = False
        self._is_paused = False

        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        if self._write_thread:
            self._write_thread.join(timeout=2.0)
            self._write_thread = None

        # 남은 큐 털기
        with self._lock:
            while not self._q.empty():
                try:
                    data = self._q.get_nowait()
                    if self._file:
                        self._file.write(data)
                        self._frames_written += len(data)
                except queue.Empty:
                    break

            if self._file:
                self._file.close()
                self._file = None

        path = getattr(self, "_current_filepath", "")

        # 빈 녹음 감지: 오디오 데이터가 전혀 없으면 콜백으로 알림
        if self._frames_written == 0 and self.on_empty_recording:
            self.on_empty_recording()

        return path

    def get_elapsed_seconds(self) -> float:
        """실제 녹음된 시간(초) — 일시정지 시간 제외."""
        if not self._is_recording or self._start_time is None:
            return 0.0

        elapsed = time.time() - self._start_time - self._paused_duration
        if self._is_paused and self._pause_start:
            elapsed -= time.time() - self._pause_start
        return max(elapsed, 0.0)

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    # ──────────────────────────────────────────
    # 내부 메서드
    # ──────────────────────────────────────────

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info,
        status: sd.CallbackFlags,
    ):
        """sounddevice 스트림 콜백: 오디오 청크를 큐에 스택."""
        if self._is_recording and not self._is_paused:
            self._q.put(indata.copy())

            # 파형 시각화용 레벨 계산 (RMS)
            if self.on_audio_level:
                rms = float(np.sqrt(np.mean(indata ** 2)))
                self.on_audio_level(rms)

    def _file_writer(self):
        """\ubc31\uadf8\ub77c\uc6b4\ub4dc\uc5d0\uc11c \uc2e4\uc2dc\uac04\uc73c\ub85c WAV \ud30c\uc77c \uae30\ub85d."""
        while self._is_recording:
            try:
                data = self._q.get(timeout=0.1)
                with self._lock:
                    if self._file:
                        self._file.write(data)
                        self._frames_written += len(data)
            except queue.Empty:
                continue
            except Exception:
                pass
