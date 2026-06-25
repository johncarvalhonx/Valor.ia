import math
import io
import os
import pathlib
import struct
import sys
import wave

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from app import api, config, core, db, stt
from app.main import create_app


def _build_wav_bytes(frame_rate=8000, channels=2, seconds=0.25, freq=440.0):
    frame_count = int(frame_rate * seconds)
    payload = bytearray()
    for idx in range(frame_count):
        sample = int(12000 * math.sin(2 * math.pi * freq * (idx / frame_rate)))
        payload.extend(struct.pack("<h", sample) * channels)

    data_size = len(payload)
    byte_rate = frame_rate * channels * 2
    block_align = channels * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        frame_rate,
        byte_rate,
        block_align,
        16,
        b"data",
        data_size,
    )
    return header + bytes(payload)


def test_sniff_audio_format_detects_wav_magic():
    wav_bytes = _build_wav_bytes()
    assert api._sniff_audio_format(wav_bytes) == "wav"


def test_to_wav_16k_mono_accepts_wav_even_with_wrong_hint():
    wav_bytes = _build_wav_bytes(frame_rate=44100, channels=2)
    out_path = api._to_wav_16k_mono(wav_bytes, "webm")

    try:
        with wave.open(out_path, "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getframerate() == 16000
            assert wf.getsampwidth() == 2
    finally:
        if os.path.exists(out_path):
            os.remove(out_path)


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_finance.db"
    monkeypatch.setattr(db, "DB_PATH", str(db_path))
    monkeypatch.setattr(api, "DATASET_PATH", str(tmp_path / "nlu_dataset.jsonl"))
    db.init_db()
    yield


def _auth_headers():
    return {}


def test_api_audio_accepts_wav_payload_with_webm_filename(temp_db, monkeypatch):
    monkeypatch.setattr(stt, "transcribe_wav", lambda *_args, **_kwargs: ("qual meu saldo", None))
    monkeypatch.setattr(core, "handle_command", lambda *_args, **_kwargs: {
        "ok": True,
        "intent": "balance",
        "reply": "Saldo atual...",
        "latency_ms": 1,
        "tts": None,
        "tts_file_path": None,
    })

    app = create_app()
    client = app.test_client()

    payload = _build_wav_bytes(frame_rate=16000, channels=1)
    response = client.post(
        "/api/audio",
        data={"audio": (io.BytesIO(payload), "audio.webm")},
        content_type="multipart/form-data",
        headers=_auth_headers(),
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["ok"] is True
    assert body["heard"] == "qual meu saldo"


def test_api_audio_returns_422_when_stt_fails(temp_db, monkeypatch):
    monkeypatch.setattr(stt, "transcribe_wav", lambda *_args, **_kwargs: (None, "empty_transcript"))

    app = create_app()
    client = app.test_client()
    payload = _build_wav_bytes(frame_rate=16000, channels=1)
    response = client.post(
        "/api/audio",
        data={"audio": (io.BytesIO(payload), "audio.wav")},
        content_type="multipart/form-data",
        headers=_auth_headers(),
    )

    assert response.status_code == 422
    body = response.get_json()
    assert body["ok"] is False
    assert body["error"] == "stt_failed"


def test_api_audio_rejects_payload_too_large(temp_db, monkeypatch):
    monkeypatch.setattr(config, "MAX_AUDIO_UPLOAD_BYTES", 1024)

    app = create_app()
    client = app.test_client()
    payload = _build_wav_bytes(frame_rate=16000, channels=1, seconds=1.0)
    response = client.post(
        "/api/audio",
        data={"audio": (io.BytesIO(payload), "audio.wav")},
        content_type="multipart/form-data",
        headers=_auth_headers(),
    )

    assert response.status_code == 413
    body = response.get_json()
    assert body["ok"] is False
    assert body["error"] in {"audio_too_large", "payload_too_large"}
