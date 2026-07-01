#!/usr/bin/env python3
from __future__ import annotations

import logging
import os
import shutil
import signal
import subprocess
import sys
import time
import gc
from pathlib import Path
from select import select
import tempfile

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import torch
from evdev import InputDevice, ecodes, list_devices
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPO_DIR = PROJECT_ROOT / "vendor" / "Fun-ASR"
MODEL_DIR = PROJECT_ROOT / "model"
RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "fun_asr_nano_local_ptt"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "fun_asr_nano_local_ptt"
FAILED_DIR = DATA_DIR / "failed_recordings"
LATEST_RESULT_FILE = DATA_DIR / "latest_result.txt"
RESULT_HISTORY_FILE = DATA_DIR / "history.log"

MODIFIER_CODES = {ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL}
TRIGGER_CODE = ecodes.KEY_F1
SEGMENT_SECONDS = 12
CHUNK_SECONDS = SEGMENT_SECONDS
POST_TRANSCRIBE_COOLDOWN_SECONDS = 0.8

sys.path.insert(0, str(REPO_DIR))

from model import FunASRNano  # type: ignore  # noqa: E402


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    force=True,
)


class LocalPTTService:
    def __init__(self) -> None:
        self.running = True
        self.pressed: set[int] = set()
        self.devices: list[InputDevice] = []
        self.recording = False
        self.recorder: subprocess.Popen | None = None
        self.recording_dir: Path | None = None
        self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        self.model = None
        self.model_kwargs = None
        self.cooldown_until = 0.0

        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FAILED_DIR.mkdir(parents=True, exist_ok=True)
        self._load_model()
        self._open_devices()

    def _load_model(self) -> None:
        logging.info("Loading local Fun-ASR Nano from %s", MODEL_DIR)
        self._notify("Fun-ASR Nano", "正在加载模型，请稍等")
        model, kwargs = FunASRNano.from_pretrained(model=str(MODEL_DIR), device=self.device)
        model.eval()
        self.model = model
        self.model_kwargs = kwargs
        logging.info("Model loaded on %s", self.device)
        self._notify("Fun-ASR Nano", "模型已加载完成，输入法已就绪")

    def _open_devices(self) -> None:
        self.devices = []
        for path in list_devices():
            try:
                dev = InputDevice(path)
                if ecodes.EV_KEY not in dev.capabilities():
                    dev.close()
                    continue
                self.devices.append(dev)
                logging.info('Opened keyboard candidate: "%s" (%s)', dev.path, dev.name)
            except Exception as exc:
                logging.warning("Failed to open %s: %s", path, exc)
        logging.info("Listening for Ctrl+F1 on %d device(s)", len(self.devices))

    def _notify(self, title: str, body: str = "") -> None:
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _simplify(self, text: str) -> str:
        if not text.strip():
            return text
        if not shutil.which("opencc"):
            return text
        proc = subprocess.run(
            ["opencc", "-c", "t2s"],
            input=text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        out = proc.stdout.decode("utf-8", errors="ignore").strip()
        return out or text

    def _copy_clipboard(self, text: str) -> None:
        subprocess.run(["wl-copy"], input=text.encode("utf-8"), check=True)

    def _persist_result(self, text: str) -> None:
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        LATEST_RESULT_FILE.write_text(text + "\n", encoding="utf-8")
        with RESULT_HISTORY_FILE.open("a", encoding="utf-8") as f:
            f.write(f"[{timestamp}]\n{text}\n\n")

    def _drain_pending_events(self) -> None:
        for dev in list(self.devices):
            try:
                while True:
                    event = dev.read_one()
                    if event is None:
                        break
            except BlockingIOError:
                pass
            except Exception:
                pass

    def _infer_text(self, audio_path: Path) -> str:
        assert self.model is not None and self.model_kwargs is not None
        with torch.inference_mode():
            res = self.model.inference(data_in=[str(audio_path)], **self.model_kwargs)
        first = res[0][0]
        text = first.get("text", "") if isinstance(first, dict) else str(first)
        del first
        del res
        return text.strip()

    def _transcribe_in_chunks(self, wav_path: Path) -> str:
        info = sf.info(str(wav_path))
        duration = float(info.frames) / float(info.samplerate)
        if duration <= CHUNK_SECONDS:
            return self._infer_text(wav_path)

        audio, sr = sf.read(str(wav_path), dtype="float32")
        if audio.ndim > 1:
            audio = audio[:, 0]

        chunk_samples = int(sr * CHUNK_SECONDS)
        texts: list[str] = []
        for i, start in enumerate(range(0, len(audio), chunk_samples)):
            end = min(start + chunk_samples, len(audio))
            chunk = audio[start:end]
            chunk_path = RUNTIME_DIR / f"{wav_path.stem}-chunk-{i:03d}.wav"
            sf.write(str(chunk_path), chunk, sr)
            try:
                part = self._infer_text(chunk_path)
                if part:
                    texts.append(part)
            finally:
                try:
                    chunk_path.unlink(missing_ok=True)
                except Exception:
                    pass
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        return "".join(texts)

    def _log_cuda_memory(self, stage: str) -> None:
        if not torch.cuda.is_available():
            return
        try:
            allocated = torch.cuda.memory_allocated() / (1024 ** 2)
            reserved = torch.cuda.memory_reserved() / (1024 ** 2)
            logging.info("CUDA memory %s: allocated=%.1fMiB reserved=%.1fMiB", stage, allocated, reserved)
        except Exception as exc:
            logging.warning("Failed to query CUDA memory at %s: %s", stage, exc)

    def _save_failed_recording(self, reason: str) -> None:
        if self.recording_dir is None or not self.recording_dir.exists():
            return
        safe_reason = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in reason)[:40]
        target = FAILED_DIR / f"{self.recording_dir.name}-{safe_reason}"
        try:
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(self.recording_dir), str(target))
            logging.warning("Saved failed recording session to %s", target)
        except Exception as exc:
            logging.warning("Failed to preserve recording session %s: %s", self.recording_dir, exc)

    def _start_recording(self) -> None:
        if self.recording:
            return
        self.recording_dir = RUNTIME_DIR / f"recording-{int(time.time() * 1000)}"
        self.recording_dir.mkdir(parents=True, exist_ok=True)
        segment_pattern = str(self.recording_dir / "segment-%03d.wav")
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "pulse",
            "-i",
            "default",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            "-f",
            "segment",
            "-segment_time",
            str(SEGMENT_SECONDS),
            "-reset_timestamps",
            "1",
            segment_pattern,
        ]
        self.recorder = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.recording = True
        logging.info("Recording started")
        self._notify("Fun-ASR Nano", "开始录音")

    def _stop_recording(self) -> None:
        if not self.recording or self.recorder is None:
            return
        try:
            if self.recorder.stdin:
                self.recorder.stdin.write(b"q\n")
                self.recorder.stdin.flush()
        except Exception:
            self.recorder.send_signal(signal.SIGINT)
        try:
            self.recorder.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.recorder.kill()
        self.recording = False
        logging.info("Recording stopped")
        self._transcribe_latest()

    def _iter_segments(self) -> list[Path]:
        if self.recording_dir is None or not self.recording_dir.exists():
            return []
        return sorted(self.recording_dir.glob("segment-*.wav"))

    def _cleanup_recording_dir(self) -> None:
        if self.recording_dir and self.recording_dir.exists():
            try:
                shutil.rmtree(self.recording_dir)
            except Exception:
                pass

    def _transcribe_latest(self) -> None:
        segments = self._iter_segments()
        if not segments:
            logging.warning("No audio segments to transcribe")
            return
        valid_segments = [seg for seg in segments if seg.stat().st_size >= 1024]
        if not valid_segments:
            logging.warning("Recorded audio segments are too small, skipping")
            self._notify("Fun-ASR Nano", "录音太短或为空")
            self._cleanup_recording_dir()
            return
        start = time.time()
        logging.info("Transcribing %d segment(s) from %s", len(valid_segments), self.recording_dir)
        text = ""
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                self._log_cuda_memory("before")
            parts: list[str] = []
            for seg in valid_segments:
                part = self._infer_text(seg)
                if part:
                    parts.append(part)
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            text = "".join(parts)
            elapsed = time.time() - start
            text = self._simplify(text).strip()
            logging.info("Transcription completed in %.2fs: %r", elapsed, text)
        except torch.OutOfMemoryError as exc:
            logging.error("CUDA OOM during transcription: %s", exc)
            self._save_failed_recording("cuda_oom")
            self._notify("Fun-ASR Nano", "显存不足，已跳过这次识别")
        except Exception as exc:
            logging.exception("Transcription failed: %s", exc)
            self._save_failed_recording("transcription_failed")
            self._notify("Fun-ASR Nano", "识别失败，请重试")
        finally:
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                self._log_cuda_memory("after")

        if not text:
            self.cooldown_until = time.monotonic() + POST_TRANSCRIBE_COOLDOWN_SECONDS
            self.pressed.clear()
            self._drain_pending_events()
            return
        self._persist_result(text)
        self._copy_clipboard(text)
        self._notify("Fun-ASR Nano", f"{text[:80]}\n已复制到剪贴板")
        self._cleanup_recording_dir()
        self.cooldown_until = time.monotonic() + POST_TRANSCRIBE_COOLDOWN_SECONDS
        self.pressed.clear()
        self._drain_pending_events()

    def handle_event(self, code: int, value: int) -> None:
        if time.monotonic() < self.cooldown_until:
            if value == 0:
                self.pressed.discard(code)
            return

        if value == 1:
            self.pressed.add(code)
        elif value == 0:
            self.pressed.discard(code)

        if not self.recording and value == 1 and code == TRIGGER_CODE and self.pressed.intersection(MODIFIER_CODES):
            self._start_recording()
            return

        if self.recording and value == 0 and (code == TRIGGER_CODE or code in MODIFIER_CODES):
            self._stop_recording()

    def run(self) -> None:
        while self.running:
            if not self.devices:
                time.sleep(1)
                self._open_devices()
                continue
            r, _, _ = select(self.devices, [], [], 1.0)
            for dev in r:
                try:
                    for event in dev.read():
                        if event.type == ecodes.EV_KEY:
                            self.handle_event(event.code, event.value)
                except OSError:
                    logging.warning("Device disconnected: %s", dev.path)
                    self._notify("Fun-ASR Nano", "输入设备发生变化，正在重新连接")
                    try:
                        dev.close()
                    except Exception:
                        pass
                    self._open_devices()
                    break


def main() -> None:
    service = LocalPTTService()

    def _shutdown(signum, _frame):
        logging.info("Received signal %s, shutting down", signum)
        service.running = False
        if service.recording:
            service._stop_recording()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    service.run()


if __name__ == "__main__":
    main()
