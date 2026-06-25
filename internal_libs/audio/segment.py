import io
import math
import os
import subprocess
import tempfile
import wave
from array import array
from pathlib import Path
from typing import BinaryIO, Optional

from .exceptions import CouldntDecodeError

DEFAULT_FFMPEG_TIMEOUT_SECONDS = 15.0


class AudioSegment:
    """Small, focused replacement for the pydub API used by this workspace."""

    def __init__(
        self,
        pcm_data: bytes,
        frame_rate: int,
        channels: int,
        sample_width: int = 2,
    ) -> None:
        if sample_width != 2:
            raise ValueError("Only 16-bit PCM is supported by local AudioSegment.")
        if channels < 1:
            raise ValueError("channels must be >= 1")
        if frame_rate < 1:
            raise ValueError("frame_rate must be >= 1")
        self._pcm_data = pcm_data or b""
        self._frame_rate = int(frame_rate)
        self._channels = int(channels)
        self._sample_width = int(sample_width)

    @property
    def frame_rate(self) -> int:
        return self._frame_rate

    @property
    def channels(self) -> int:
        return self._channels

    @property
    def sample_width(self) -> int:
        return self._sample_width

    @property
    def dBFS(self) -> float:
        samples = self._samples()
        if not samples:
            return float("-inf")
        square_sum = 0.0
        for sample in samples:
            square_sum += float(sample) * float(sample)
        rms = math.sqrt(square_sum / len(samples))
        if rms <= 0.0:
            return float("-inf")
        return 20.0 * math.log10(rms / 32767.0)

    @classmethod
    def from_file(cls, file_obj_or_path, format: Optional[str] = None):
        fmt = _normalize_format(format)
        payload, source_path = _read_audio_payload(file_obj_or_path)

        if source_path is not None:
            if fmt is None:
                fmt = _normalize_format(Path(source_path).suffix.lstrip("."))
            if fmt in {"wav", "wave"}:
                try:
                    return _load_wav_segment_from_path(source_path)
                except Exception:
                    pass
            wav_bytes = _decode_with_ffmpeg_from_path(source_path)
            return _load_wav_segment_from_bytes(wav_bytes)

        if fmt in {"wav", "wave"}:
            try:
                return _load_wav_segment_from_bytes(payload)
            except Exception:
                pass
        wav_bytes = _decode_with_ffmpeg_from_bytes(payload, fmt)
        return _load_wav_segment_from_bytes(wav_bytes)

    def set_channels(self, channels: int):
        target_channels = int(channels)
        if target_channels == self.channels:
            return self
        if target_channels < 1:
            raise ValueError("channels must be >= 1")

        samples = self._samples()
        if not samples:
            return AudioSegment(b"", self.frame_rate, target_channels, self.sample_width)

        frame_count = len(samples) // self.channels
        out = array("h")

        if target_channels == 1:
            for frame_idx in range(frame_count):
                start = frame_idx * self.channels
                frame = samples[start : start + self.channels]
                out.append(int(sum(frame) / len(frame)))
            return AudioSegment(_samples_to_bytes(out), self.frame_rate, 1, self.sample_width)

        if self.channels == 1:
            for sample in samples:
                for _ in range(target_channels):
                    out.append(sample)
            return AudioSegment(
                _samples_to_bytes(out), self.frame_rate, target_channels, self.sample_width
            )

        raise ValueError(
            f"Unsupported channel conversion {self.channels} -> {target_channels}."
        )

    def set_frame_rate(self, frame_rate: int):
        target_rate = int(frame_rate)
        if target_rate == self.frame_rate:
            return self
        if target_rate < 1:
            raise ValueError("frame_rate must be >= 1")

        samples = self._samples()
        if not samples:
            return AudioSegment(b"", target_rate, self.channels, self.sample_width)

        frame_count = len(samples) // self.channels
        if frame_count <= 1:
            return AudioSegment(self._pcm_data, target_rate, self.channels, self.sample_width)

        new_frame_count = max(
            1, int(round(frame_count * (float(target_rate) / float(self.frame_rate))))
        )
        out = array("h")

        if new_frame_count == 1:
            for ch in range(self.channels):
                out.append(samples[ch])
            return AudioSegment(_samples_to_bytes(out), target_rate, self.channels, 2)

        for new_idx in range(new_frame_count):
            src_pos = (new_idx * (frame_count - 1)) / (new_frame_count - 1)
            left = int(math.floor(src_pos))
            right = min(left + 1, frame_count - 1)
            frac = src_pos - left
            for ch in range(self.channels):
                left_sample = samples[left * self.channels + ch]
                right_sample = samples[right * self.channels + ch]
                sample = left_sample + (right_sample - left_sample) * frac
                out.append(_clamp_i16(int(round(sample))))

        return AudioSegment(_samples_to_bytes(out), target_rate, self.channels, 2)

    def set_sample_width(self, sample_width: int):
        target_width = int(sample_width)
        if target_width != 2:
            raise ValueError("Only 16-bit output is supported by local AudioSegment.")
        return self

    def apply_gain(self, gain_db: float):
        factor = math.pow(10.0, float(gain_db) / 20.0)
        samples = self._samples()
        out = array("h")
        for sample in samples:
            out.append(_clamp_i16(int(round(sample * factor))))
        return AudioSegment(_samples_to_bytes(out), self.frame_rate, self.channels, 2)

    def export(self, out_f, format: str = "wav"):
        fmt = _normalize_format(format) or "wav"
        if fmt not in {"wav", "wave"}:
            raise ValueError("Only WAV export is supported by local AudioSegment.")

        if isinstance(out_f, (str, os.PathLike)):
            with wave.open(str(out_f), "wb") as wf:
                _write_wav(wf, self._pcm_data, self.channels, self.sample_width, self.frame_rate)
            return out_f

        if hasattr(out_f, "write"):
            with wave.open(out_f, "wb") as wf:
                _write_wav(wf, self._pcm_data, self.channels, self.sample_width, self.frame_rate)
            return out_f

        raise TypeError("out_f must be a file path or file-like object.")

    def _samples(self):
        data = array("h")
        data.frombytes(self._pcm_data)
        if _is_big_endian():
            data.byteswap()
        return data


def _is_big_endian() -> bool:
    return os.sys.byteorder != "little"


def _samples_to_bytes(samples: array) -> bytes:
    if _is_big_endian():
        clone = array("h", samples)
        clone.byteswap()
        return clone.tobytes()
    return samples.tobytes()


def _clamp_i16(value: int) -> int:
    if value > 32767:
        return 32767
    if value < -32768:
        return -32768
    return value


def _normalize_format(fmt: Optional[str]) -> Optional[str]:
    if not fmt:
        return None
    cleaned = str(fmt).strip().lower()
    if cleaned.startswith("."):
        cleaned = cleaned[1:]
    return cleaned or None


def _read_audio_payload(file_obj_or_path) -> tuple[bytes, Optional[str]]:
    if isinstance(file_obj_or_path, (str, os.PathLike)):
        path = str(file_obj_or_path)
        with open(path, "rb") as handle:
            return handle.read(), path

    if hasattr(file_obj_or_path, "read"):
        payload = file_obj_or_path.read()
        if not isinstance(payload, (bytes, bytearray)):
            raise CouldntDecodeError("Audio stream did not return bytes.")
        return bytes(payload), None

    raise CouldntDecodeError("Unsupported audio input type.")


def _load_wav_segment_from_path(path: str) -> AudioSegment:
    with wave.open(path, "rb") as wf:
        return _build_segment_from_wave_reader(wf)


def _load_wav_segment_from_bytes(payload: bytes) -> AudioSegment:
    with wave.open(io.BytesIO(payload), "rb") as wf:
        return _build_segment_from_wave_reader(wf)


def _build_segment_from_wave_reader(wf: wave.Wave_read) -> AudioSegment:
    channels = wf.getnchannels()
    sample_width = wf.getsampwidth()
    frame_rate = wf.getframerate()
    frames = wf.readframes(wf.getnframes())
    if sample_width != 2:
        raise CouldntDecodeError(
            f"Unsupported WAV sample width {sample_width}; expected 16-bit PCM."
        )
    return AudioSegment(frames, frame_rate, channels, sample_width)


def _decode_with_ffmpeg_from_path(path: str) -> bytes:
    with tempfile.TemporaryDirectory(prefix="audio_decode_") as temp_dir:
        out_path = os.path.join(temp_dir, "decoded.wav")
        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                path,
                "-acodec",
                "pcm_s16le",
                "-f",
                "wav",
                out_path,
            ]
        )
        with open(out_path, "rb") as handle:
            return handle.read()


def _decode_with_ffmpeg_from_bytes(payload: bytes, fmt: Optional[str]) -> bytes:
    if not payload:
        raise CouldntDecodeError("Audio payload is empty.")

    suffix = "." + (fmt or "bin")
    with tempfile.TemporaryDirectory(prefix="audio_decode_") as temp_dir:
        in_path = os.path.join(temp_dir, f"input{suffix}")
        out_path = os.path.join(temp_dir, "decoded.wav")
        with open(in_path, "wb") as handle:
            handle.write(payload)

        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                in_path,
                "-acodec",
                "pcm_s16le",
                "-f",
                "wav",
                out_path,
            ]
        )
        with open(out_path, "rb") as handle:
            return handle.read()


def _run_ffmpeg(cmd: list[str]) -> None:
    timeout_seconds = DEFAULT_FFMPEG_TIMEOUT_SECONDS
    raw_timeout = os.getenv("AUDIO_DECODE_TIMEOUT_SECONDS")
    if raw_timeout not in {None, ""}:
        try:
            timeout_seconds = max(2.0, min(120.0, float(str(raw_timeout).strip())))
        except (TypeError, ValueError):
            timeout_seconds = DEFAULT_FFMPEG_TIMEOUT_SECONDS

    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise CouldntDecodeError(
            "ffmpeg was not found in PATH and is required for this audio format."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise CouldntDecodeError(
            f"ffmpeg decode timed out after {timeout_seconds:.1f}s."
        ) from exc

    if proc.returncode != 0:
        details = (proc.stderr or proc.stdout or "Unknown ffmpeg error").strip()
        raise CouldntDecodeError(f"ffmpeg decode failed: {details}")


def _write_wav(
    wf: wave.Wave_write,
    pcm_data: bytes,
    channels: int,
    sample_width: int,
    frame_rate: int,
) -> None:
    wf.setnchannels(int(channels))
    wf.setsampwidth(int(sample_width))
    wf.setframerate(int(frame_rate))
    wf.writeframes(pcm_data)
