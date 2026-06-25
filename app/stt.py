from __future__ import annotations

import json
import logging
import os
import wave
from dataclasses import dataclass, field
from typing import Callable

from .config import (
    USE_VOSK,
    VOSK_ENABLE_WORD_CONFIDENCE,
    VOSK_GRAMMAR_PATH,
    VOSK_MODEL_DIR,
)

logger = logging.getLogger("voice_finance.stt")

_vosk_model = None
_model_load_attempted = False
_model_error = None
_vosk_log_level_configured = False
_last_transcription_meta: dict | None = None


@dataclass(slots=True)
class STTResult:
    text: str | None
    error: str | None
    confidence: float | None = None
    raw_text: str | None = None
    sample_rate: int | None = None
    segments: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    engine: str = "vosk"

    def to_dict(self) -> dict:
        return {
            "engine": self.engine,
            "text": self.text,
            "raw_text": self.raw_text,
            "error": self.error,
            "confidence": round(self.confidence, 4) if self.confidence is not None else None,
            "sample_rate": self.sample_rate,
            "segments": list(self.segments),
            "warnings": list(self.warnings),
        }


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _load_model_retry_without_rescore(model_dir: str, model_factory: Callable[[str], object]):
    """Retry model load with rescore dir temporarily hidden (workaround for bad CARPA files)."""
    rescore_dir = os.path.join(model_dir, "rescore")
    if not os.path.isdir(rescore_dir):
        return None

    temp_dir = f"{rescore_dir}.tmp_disabled"
    if os.path.exists(temp_dir):
        logger.warning("Temporary rescore disable path already exists: %s", temp_dir)
        return None

    try:
        os.rename(rescore_dir, temp_dir)
    except OSError as exc:
        logger.warning("Could not temporarily disable rescore dir: %s", exc)
        return None

    try:
        model = model_factory(model_dir)
        logger.warning(
            "Loaded Vosk model with rescore disabled. Check file integrity of %s",
            os.path.join(model_dir, "rescore", "G.carpa"),
        )
        return model
    except Exception:
        return None
    finally:
        try:
            if os.path.isdir(temp_dir) and not os.path.exists(rescore_dir):
                os.rename(temp_dir, rescore_dir)
        except OSError as restore_exc:
            logger.warning("Could not restore rescore dir after load attempt: %s", restore_exc)


def _configure_vosk_log_level(set_log_level: Callable[[int], None]):
    global _vosk_log_level_configured
    if _vosk_log_level_configured:
        return
    raw_level = os.getenv("VOSK_LOG_LEVEL", "-1")
    try:
        level = int(str(raw_level).strip())
    except (TypeError, ValueError):
        level = -1
    try:
        set_log_level(level)
    except Exception:
        logger.debug("Unable to set Vosk log level", exc_info=True)
    _vosk_log_level_configured = True


def _ensure_model_loaded():
    global _vosk_model, _model_load_attempted, _model_error
    if _model_load_attempted:
        return _vosk_model

    _model_load_attempted = True

    if not USE_VOSK:
        _model_error = "USE_VOSK desativado"
        return None

    if not os.path.isdir(VOSK_MODEL_DIR):
        _model_error = f"Diretorio do modelo Vosk nao encontrado: {VOSK_MODEL_DIR}"
        logger.warning(_model_error)
        return None

    model_factory = None
    try:
        from vosk import Model, SetLogLevel
        model_factory = Model

        _configure_vosk_log_level(SetLogLevel)

        force_disable_rescore = _env_bool("VOSK_DISABLE_RESCORE", default=False)
        if force_disable_rescore:
            forced_model = _load_model_retry_without_rescore(VOSK_MODEL_DIR, model_factory)
            if forced_model is not None:
                _vosk_model = forced_model
                _model_error = None
                logger.info("Vosk model loaded from %s (rescore disabled by VOSK_DISABLE_RESCORE)", VOSK_MODEL_DIR)
                return _vosk_model
            logger.warning(
                "VOSK_DISABLE_RESCORE=1, but model could not load with rescore disabled. "
                "Trying normal model load."
            )

        _vosk_model = model_factory(VOSK_MODEL_DIR)
        _model_error = None
        logger.info("Vosk model loaded from %s", VOSK_MODEL_DIR)
    except Exception as exc:
        retry_model = None
        if model_factory is not None:
            retry_model = _load_model_retry_without_rescore(VOSK_MODEL_DIR, model_factory)
        if retry_model is not None:
            _vosk_model = retry_model
            _model_error = None
            logger.warning(
                "Initial Vosk load failed (%s). Continuing with rescore disabled.",
                exc,
            )
            logger.info("Vosk model loaded from %s (without rescore)", VOSK_MODEL_DIR)
        else:
            _model_error = f"Falha ao carregar Vosk: {exc}"
            logger.exception("Could not initialize Vosk model")
            _vosk_model = None

    return _vosk_model


def _safe_json_load(raw: str | bytes | None) -> dict:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {}


def _load_vosk_grammar() -> str | None:
    path = (VOSK_GRAMMAR_PATH or "").strip()
    if not path:
        return None
    if not os.path.isfile(path):
        logger.warning("VOSK_GRAMMAR_PATH not found: %s", path)
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, list):
            return json.dumps(payload, ensure_ascii=False)
        logger.warning("VOSK_GRAMMAR_PATH must point to a JSON list. Got: %s", type(payload).__name__)
    except Exception as exc:
        logger.warning("Failed to read Vosk grammar file %s: %s", path, exc)
    return None


def _extract_word_confidence(payload: dict) -> list[float]:
    if not payload:
        return []
    items = payload.get("result") or []
    values: list[float] = []
    for item in items:
        try:
            conf = float(item.get("conf"))
        except (TypeError, ValueError):
            continue
        if 0.0 <= conf <= 1.0:
            values.append(conf)
    return values


def _build_recognizer(model, rate: int):
    from vosk import KaldiRecognizer

    grammar = _load_vosk_grammar()
    if grammar:
        logger.info("Using constrained Vosk grammar from %s", VOSK_GRAMMAR_PATH)
        return KaldiRecognizer(model, rate, grammar)
    return KaldiRecognizer(model, rate)


def _transcribe_wav_internal(path: str) -> STTResult:
    model = _ensure_model_loaded()
    if model is None:
        return STTResult(text=None, error=_model_error or "Vosk STT nao configurado")

    try:
        with wave.open(path, "rb") as wf:
            if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                return STTResult(text=None, error="Esperado WAV mono 16-bit")
            rate = wf.getframerate()
            if rate not in (8000, 16000):
                return STTResult(text=None, error=f"Taxa de amostragem nao suportada: {rate}")

            rec = _build_recognizer(model, rate)
            if VOSK_ENABLE_WORD_CONFIDENCE:
                try:
                    rec.SetWords(True)
                except Exception:
                    logger.debug("Recognizer does not support SetWords", exc_info=True)

            segments: list[dict] = []
            texts: list[str] = []
            confidence_values: list[float] = []

            while True:
                data = wf.readframes(4000)
                if len(data) == 0:
                    break
                if rec.AcceptWaveform(data):
                    payload = _safe_json_load(rec.Result())
                    seg_text = (payload.get("text") or "").strip()
                    seg_conf = _extract_word_confidence(payload)
                    if seg_text:
                        texts.append(seg_text)
                    confidence_values.extend(seg_conf)
                    segments.append(
                        {
                            "text": seg_text,
                            "confidence": round(sum(seg_conf) / len(seg_conf), 4) if seg_conf else None,
                        }
                    )

            final_payload = _safe_json_load(rec.FinalResult())
            final_text = (final_payload.get("text") or "").strip()
            final_conf = _extract_word_confidence(final_payload)
            if final_text:
                texts.append(final_text)
            confidence_values.extend(final_conf)
            segments.append(
                {
                    "text": final_text,
                    "confidence": round(sum(final_conf) / len(final_conf), 4) if final_conf else None,
                }
            )

            raw_joined = " ".join(chunk for chunk in texts if chunk).strip()
            full_text = raw_joined if raw_joined else None
            confidence = None
            if confidence_values:
                confidence = sum(confidence_values) / len(confidence_values)

            warnings: list[str] = []
            if confidence is not None and confidence < 0.62:
                warnings.append("low_stt_confidence")
            if not full_text:
                warnings.append("empty_transcript")

            return STTResult(
                text=full_text,
                error=None if full_text else "empty_transcript",
                confidence=confidence,
                raw_text=" ".join(chunk.get("text", "") for chunk in segments if chunk.get("text")).strip() or None,
                sample_rate=rate,
                segments=segments,
                warnings=warnings,
            )
    except Exception as exc:
        return STTResult(text=None, error=f"Invalid WAV: {exc}")


def transcribe_wav_detailed(path: str) -> STTResult:
    """Transcribe WAV and return transcript plus diagnostic metadata."""
    return _transcribe_wav_internal(path)


def transcribe_wav(path: str):
    """Transcreve WAV mono 16-bit com Vosk. Retorna (texto, erro)."""
    global _last_transcription_meta
    result = _transcribe_wav_internal(path)
    _last_transcription_meta = result.to_dict()
    return result.text, result.error


def get_last_transcription_meta() -> dict | None:
    if _last_transcription_meta is None:
        return None
    return dict(_last_transcription_meta)
