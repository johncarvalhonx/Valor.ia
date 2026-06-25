import io
import math
import struct
import subprocess
import wave

from flask import Flask, jsonify
from flask_cors import CORS
from pydub import AudioSegment
import pyttsx3
import pytest

from internal_libs.audio import segment as audio_segment
from internal_libs.audio.exceptions import CouldntDecodeError


def _build_wav_bytes(frame_rate=8000, channels=2, seconds=0.1, freq=440.0):
    frame_count = int(frame_rate * seconds)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(frame_rate)
        for idx in range(frame_count):
            sample = int(12000 * math.sin(2 * math.pi * freq * (idx / frame_rate)))
            frame = struct.pack("<h", sample) * channels
            wf.writeframesraw(frame)
    return buffer.getvalue()


def test_local_audiosegment_pipeline_roundtrip():
    payload = _build_wav_bytes()
    segment = AudioSegment.from_file(io.BytesIO(payload), format="wav")
    converted = segment.set_channels(1).set_frame_rate(16000).set_sample_width(2)

    assert converted.channels == 1
    assert converted.frame_rate == 16000
    assert converted.sample_width == 2
    assert converted.dBFS < 0.0

    out = io.BytesIO()
    converted.export(out, format="wav")
    out.seek(0)
    with wave.open(out, "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
        assert wf.getsampwidth() == 2


def test_local_cors_applies_only_configured_paths():
    app = Flask(__name__)
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    @app.route("/api/ping")
    def ping():
        return jsonify({"ok": True})

    @app.route("/health")
    def health():
        return jsonify({"ok": True})

    client = app.test_client()
    api_resp = client.get("/api/ping", headers={"Origin": "http://localhost"})
    root_resp = client.get("/health", headers={"Origin": "http://localhost"})

    assert api_resp.headers.get("Access-Control-Allow-Origin") == "*"
    assert root_resp.headers.get("Access-Control-Allow-Origin") is None


def test_local_cors_reflects_requested_preflight_headers():
    app = Flask(__name__)
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    @app.route("/api/text", methods=["POST"])
    def text():
        return jsonify({"ok": True})

    client = app.test_client()
    resp = client.options(
        "/api/text",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrftoken",
        },
    )

    assert resp.status_code == 200
    allow_headers = (resp.headers.get("Access-Control-Allow-Headers") or "").lower()
    assert "content-type" in allow_headers
    assert "x-csrftoken" in allow_headers


def test_local_cors_credentials_with_wildcard_reflects_origin():
    app = Flask(__name__)
    CORS(app, resources={r"/api/*": {"origins": "*", "supports_credentials": True}})

    @app.route("/api/ping")
    def ping():
        return jsonify({"ok": True})

    client = app.test_client()
    resp = client.get("/api/ping", headers={"Origin": "http://localhost:5173"})

    assert resp.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
    assert resp.headers.get("Access-Control-Allow-Credentials") == "true"


def test_local_pyttsx3_engine_dispatches_queue(tmp_path):
    engine = pyttsx3.init()
    calls = []

    class FakeBackend:
        def list_voices(self):
            return [pyttsx3.Voice(id="voice-1", name="Voice 1")]

        def synthesize(self, text, path, voice, rate, volume):
            calls.append(
                {
                    "text": text,
                    "path": path,
                    "voice": voice,
                    "rate": rate,
                    "volume": volume,
                }
            )

    engine._backend = FakeBackend()
    engine.setProperty("voice", "voice-1")
    engine.setProperty("rate", 180)
    engine.setProperty("volume", 0.7)

    out_path = tmp_path / "tts.wav"
    engine.save_to_file("teste", str(out_path))
    engine.runAndWait()

    assert len(calls) == 1
    assert calls[0]["voice"] == "voice-1"
    assert calls[0]["rate"] == 180
    assert abs(calls[0]["volume"] - 0.7) < 0.001


def test_local_audiosegment_ffmpeg_honors_decode_timeout(monkeypatch):
    captured = {}

    class _Proc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _fake_run(*_args, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        return _Proc()

    monkeypatch.setenv("AUDIO_DECODE_TIMEOUT_SECONDS", "7")
    monkeypatch.setattr(audio_segment.subprocess, "run", _fake_run)

    audio_segment._run_ffmpeg(["ffmpeg", "-version"])
    assert captured["timeout"] == 7.0


def test_local_audiosegment_ffmpeg_timeout_raises_decode_error(monkeypatch):
    def _fake_run(*_args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=kwargs.get("timeout", 0))

    monkeypatch.setenv("AUDIO_DECODE_TIMEOUT_SECONDS", "6")
    monkeypatch.setattr(audio_segment.subprocess, "run", _fake_run)

    with pytest.raises(CouldntDecodeError):
        audio_segment._run_ffmpeg(["ffmpeg", "-version"])
