import datetime
import hashlib
import hmac
import io
import json
import logging
import math
import mimetypes
import os
import shutil
import tempfile
import threading
import time
import uuid
from typing import Optional

from flask import Blueprint, jsonify, request, send_from_directory
from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError

from . import config, core, stt, nlu, db
from .console_events import Category, emit as emit_console_event
from .nlu import refresh_model, INTENT_DATA

bp = Blueprint("api", __name__, url_prefix="/api")
logger = logging.getLogger("voice_finance.api")

ALLOWED_UI_CATEGORIES = {
    Category.SITE,
    Category.USUARIO,
    Category.CHAT,
    Category.MICROFONE,
    Category.ARDUINO,
    Category.ERRO,
}
ALLOWED_UI_LEVELS = {"info", "ok", "warning", "error"}
MAX_UI_EVENT_MESSAGE_CHARS = 240
DATASET_PATH = os.path.join(config.BASE_DIR, "nlu_dataset.jsonl")
DATASET_MAX_EXAMPLES = 900
DATASET_LOCK = threading.RLock()
ALLOWED_DATASET_INTENTS = {intent for _text, intent in INTENT_DATA if intent and intent != "unknown"}


class AudioPayloadError(RuntimeError):
    def __init__(self, *, error: str, details: str, status_code: int = 400):
        super().__init__(details)
        self.error = str(error or "invalid_audio")
        self.details = str(details or "O áudio enviado é inválido.")
        self.status_code = int(status_code)


def _extract_bearer_token(header_value: str | None) -> str:
    raw = str(header_value or "").strip()
    if not raw:
        return ""
    parts = raw.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return ""
    return parts[1].strip()


def _secure_token_match(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    try:
        return hmac.compare_digest(provided, expected)
    except Exception:
        return False


@bp.before_request
def enforce_api_security():
    if request.method == "OPTIONS":
        return None

    is_nlu_admin_path = request.path.startswith("/api/nlu/")

    if is_nlu_admin_path:
        if not config.ENABLE_NLU_ADMIN_ENDPOINTS:
            return jsonify(
                {
                    "ok": False,
                    "error": "admin_endpoint_disabled",
                    "details": "Os endpoints administrativos de NLU estão desativados neste ambiente.",
                }
            ), 403
        bearer_token = _extract_bearer_token(request.headers.get("Authorization"))
        if not _secure_token_match(bearer_token, config.API_ADMIN_TOKEN):
            return jsonify(
                {
                    "ok": False,
                    "error": "admin_forbidden",
                    "details": "É necessário um token administrativo para este endpoint.",
                }
            ), 403

    return None


def _new_correlation_id() -> str:
    return f"cmd-{uuid.uuid4().hex[:12]}"


def _preview_text(value: object, limit: int = 90) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _emit_command_result_event(result: dict | None) -> None:
    if not isinstance(result, dict):
        return
    intent = str(result.get("intent") or "desconhecida")
    ok = bool(result.get("ok"))
    confidence = result.get("confidence")
    reply = result.get("reply") or ""
    correlation_id = result.get("correlation_id")
    payload = {
        "intent": intent,
        "confiança": confidence,
        "latency_ms": result.get("latency_ms"),
        "resposta": _preview_text(reply, limit=160),
        "correlation_id": correlation_id,
    }
    emit_console_event(
        Category.IA,
        f"Intenção '{intent}' processada ({'ok' if ok else 'falhou'})",
        level="ok" if ok else "warning",
        payload=payload,
    )
    if result.get("tts_file_path"):
        emit_console_event(
            Category.IA,
            "Áudio TTS gerado",
            payload={"arquivo": result.get("tts_file_path")},
        )


def _log_api_pipeline(correlation_id: str, event: str, payload: dict | None = None):
    data = {
        "event": event,
        "correlation_id": correlation_id,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    if payload:
        data.update(payload)
    logger.info("api_pipeline=%s", json.dumps(data, ensure_ascii=True, sort_keys=True, default=str))


@bp.after_request
def set_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@bp.route("/text", methods=["POST"])
def api_text():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    correlation_id = _new_correlation_id()
    if not text:
        return jsonify({"ok": False, "error": "empty_text", "correlation_id": correlation_id}), 400
    if len(text) > config.MAX_COMMAND_CHARS:
        return jsonify({
            "ok": False,
            "error": "text_too_long",
            "details": f"O comando ultrapassa o limite de {config.MAX_COMMAND_CHARS} caracteres.",
            "correlation_id": correlation_id,
        }), 400

    # Ignore ad-hoc retrain requests in command payloads.
    if data.get("retrain"):
        logger.warning("Ignoring retrain flag in /api/text payload")

    try:
        _log_api_pipeline(
            correlation_id,
            "text_received",
            {"source": "pc-ui", "chars": len(text)},
        )
        emit_console_event(
            Category.CHAT,
            "Mensagem recebida do site",
            payload={"texto": _preview_text(text), "correlation_id": correlation_id},
        )
        result = core.handle_command(
            text,
            source="pc-ui",
            correlation_id=correlation_id,
            pipeline_trace={"input": {"mode": "text", "chars": len(text)}},
        )
        _append_nlu_example(text, result.get("intent"), bool(result.get("ok")))
        _emit_command_result_event(result)
        return jsonify(result), 200
    except Exception:
        logger.exception("Unexpected error while handling /api/text")
        emit_console_event(
            Category.ERRO,
            "Falha ao processar /api/text",
            payload={"correlation_id": correlation_id},
            level="error",
        )
        return jsonify({
            "ok": False,
            "error": "internal_error",
            "details": "O servidor encontrou um erro ao processar o pedido.",
            "correlation_id": correlation_id,
        }), 500


@bp.route("/audio", methods=["POST"])
def api_audio():
    correlation_id = _new_correlation_id()
    try:
        raw_bytes, fmt_hint = _extract_audio_payload(request)
    except AudioPayloadError as exc:
        return jsonify(
            {
                "ok": False,
                "error": exc.error,
                "details": exc.details,
                "correlation_id": correlation_id,
            }
        ), exc.status_code
    if not raw_bytes:
        return jsonify({"ok": False, "error": "no_audio", "correlation_id": correlation_id}), 400

    audio_meta = {
        "bytes": len(raw_bytes),
        "format_hint": fmt_hint,
        "sha1_prefix": hashlib.sha1(raw_bytes).hexdigest()[:12],
    }
    _log_api_pipeline(correlation_id, "audio_received", audio_meta)
    emit_console_event(
        Category.MICROFONE,
        f"Áudio recebido do site ({len(raw_bytes)} bytes, formato={fmt_hint or 'desconhecido'})",
        payload={"correlation_id": correlation_id, **audio_meta},
    )

    try:
        logger.debug("Incoming audio: %d bytes, fmt_hint=%s", len(raw_bytes), fmt_hint)
        tmp_path = _to_wav_16k_mono(raw_bytes, fmt_hint)
    except AudioPayloadError as exc:
        logger.warning("Audio conversion rejected: %s", exc.details)
        return jsonify(
            {
                "ok": False,
                "error": exc.error,
                "details": exc.details,
                "correlation_id": correlation_id,
            }
        ), exc.status_code
    except Exception as exc:
        logger.warning("Audio conversion failed: %s", exc)
        return jsonify({
            "ok": False,
            "error": "invalid_audio",
            "details": "Não foi possível ler o áudio enviado. Verifique o microfone e tente novamente.",
            "correlation_id": correlation_id,
        }), 400

    _maybe_save_upload(tmp_path)

    # Basic loudness/level check to catch silence
    silent = _is_silence(tmp_path)
    if silent:
        logger.warning("Audio appears silent, skipping STT")
        emit_console_event(
            Category.MICROFONE,
            "Áudio considerado silencioso (STT ignorado)",
            level="warning",
            payload={"correlation_id": correlation_id},
        )
        os.remove(tmp_path)
        return jsonify(
            {
                "ok": False,
                "error": "silent_audio",
                "reply": "Não detectei fala no áudio. Tente novamente mais perto do microfone.",
                "correlation_id": correlation_id,
            }
        ), 422

    stt_meta = {}
    try:
        stt_start = time.time()
        transcript, stt_error = stt.transcribe_wav(tmp_path)
        stt_ms = (time.time() - stt_start) * 1000.0
        stt_meta = stt.get_last_transcription_meta() or {}
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            logger.warning("Unable to remove temporary audio file: %s", tmp_path)

    if stt_error or not transcript:
        logger.warning("STT failed: %s", stt_error or "empty_transcript")
        emit_console_event(
            Category.ERRO,
            f"Falha no STT: {stt_error or 'transcrição vazia'}",
            level="error",
            payload={"correlation_id": correlation_id, **(stt_meta or {})},
        )
        return jsonify({
            "ok": False,
            "error": "stt_failed",
            "details": stt_error or "empty_transcript",
            "reply": "Não consegui entender o que foi dito. Tente falar mais perto do microfone.",
            "correlation_id": correlation_id,
            "stt_confidence": stt_meta.get("confidence"),
        }), 422

    is_esp32 = (request.headers.get("X-Client") or "").strip().lower() == "esp32"
    audio_source = "esp32" if is_esp32 else "mobile-web"

    emit_console_event(
        Category.MICROFONE,
        f"Transcrição concluída ({stt_ms:.0f} ms): \"{_preview_text(transcript)}\"",
        level="ok",
        payload={
            "correlation_id": correlation_id,
            "fonte": audio_source,
            "stt_confidence": stt_meta.get("confidence"),
        },
    )

    try:
        result = core.handle_command(
            transcript,
            source=audio_source,
            stt_latency_ms=stt_ms,
            correlation_id=correlation_id,
            pipeline_trace={
                "audio": audio_meta,
                "stt": stt_meta,
            },
            stt_confidence=stt_meta.get("confidence"),
        )
        result["heard"] = transcript
        result["stt_confidence"] = stt_meta.get("confidence")
        _append_nlu_example(transcript, result.get("intent"), bool(result.get("ok")))
        _emit_command_result_event(result)
        return jsonify(result), 200
    except Exception:
        logger.exception("Unexpected error while handling /api/audio")
        emit_console_event(
            Category.ERRO,
            "Falha ao processar /api/audio",
            level="error",
            payload={"correlation_id": correlation_id},
        )
        return jsonify({
            "ok": False,
            "error": "nlu_failed",
            "reply": "Não consegui processar esse pedido. Tente novamente de forma mais específica.",
            "correlation_id": correlation_id,
        }), 500


@bp.route("/tts/<file_id>")
def api_tts(file_id):
    guessed, _enc = mimetypes.guess_type(file_id)
    mimetype = guessed or "application/octet-stream"
    # Windows mimetypes may report audio/mp3; IANA standard is audio/mpeg.
    if mimetype == "audio/mp3":
        mimetype = "audio/mpeg"
    return send_from_directory(
        config.TTS_OUTPUT_DIR,
        file_id,
        mimetype=mimetype,
    )


@bp.route("/summary")
def api_summary():
    try:
        return jsonify(core.get_summary())
    except Exception:
        logger.exception("Failed to fetch summary")
        return jsonify({
            "ok": False,
            "error": "internal_error",
            "details": "Não foi possível carregar o resumo agora.",
        }), 500


@bp.route("/planner")
def api_planner():
    months, error = _parse_query_int(
        "months",
        default=1,
        minimum=1,
        maximum=config.MAX_PLANNER_MONTHS,
    )
    if error:
        return jsonify({"ok": False, "error": "invalid_months", "details": error}), 400
    try:
        return jsonify(core.get_planner_summary(months=months))
    except Exception:
        logger.exception("Failed to fetch planner summary")
        return jsonify({
            "ok": False,
            "error": "internal_error",
            "details": "Could not fetch planner data.",
        }), 500


@bp.route("/tips")
def api_tips():
    try:
        return jsonify({"ok": True, "tips": core.get_financial_tips()})
    except Exception:
        logger.exception("Failed to fetch tips")
        return jsonify({"ok": False, "error": "internal_error"}), 500


@bp.route("/goals", methods=["GET", "POST"])
def api_goals():
    if request.method == "GET":
        try:
            return jsonify({"ok": True, "goals": db.get_goals()})
        except Exception:
            logger.exception("Failed to fetch goals")
            return jsonify({"ok": False, "error": "internal_error"}), 500

    payload = request.get_json(silent=True) or {}
    name = " ".join(str(payload.get("name") or "").split()) or "Meta financeira"
    target_amount = payload.get("target_amount")
    target_date = payload.get("target_date")
    if target_amount is None:
        return jsonify({"ok": False, "error": "missing_target_amount"}), 400

    amount_value, amount_error = _parse_positive_amount(target_amount, field_name="target_amount")
    if amount_error:
        return jsonify({"ok": False, "error": "invalid_target_amount", "details": amount_error}), 400

    target_date_value, target_date_error = _parse_optional_iso_date(target_date, field_name="target_date")
    if target_date_error:
        return jsonify({"ok": False, "error": "invalid_target_date", "details": target_date_error}), 400
    if target_date_value:
        target_day = datetime.date.fromisoformat(target_date_value)
        today = datetime.date.today()
        if target_day < today:
            return jsonify({
                "ok": False,
                "error": "invalid_target_date",
                "details": (
                    f"Parâmetro 'target_date' não pode ser anterior à data atual ({today.isoformat()})."
                ),
            }), 400

    if db.get_goal_by_name(name):
        return jsonify({
            "ok": False,
            "error": "goal_name_exists",
            "details": f"Já existe uma meta com o nome '{name}'.",
        }), 409

    try:
        goal_id = db.add_goal(name, amount_value, target_date=target_date_value)
        return jsonify({"ok": True, "id": goal_id}), 200
    except Exception:
        logger.exception("Failed to create goal")
        emit_console_event(
            Category.ERRO,
            "Falha ao criar meta",
            level="error",
            payload={"name": name},
        )
        return jsonify({"ok": False, "error": "goal_create_failed"}), 500


@bp.route("/goals/<int:goal_id>", methods=["DELETE"])
def api_goal_delete(goal_id: int):
    try:
        goal = db.get_goal_by_id(goal_id)
        if not goal:
            return jsonify({"ok": False, "error": "goal_not_found"}), 404
        deleted = db.delete_goal(goal_id)
        if deleted <= 0:
            return jsonify({"ok": False, "error": "goal_not_found"}), 404
        return jsonify({"ok": True, "id": goal_id, "name": goal.get("name")}), 200
    except Exception:
        logger.exception("Failed to delete goal")
        emit_console_event(
            Category.ERRO,
            "Falha ao remover meta",
            level="error",
            payload={"id": goal_id},
        )
        return jsonify({"ok": False, "error": "goal_delete_failed"}), 500


@bp.route("/plans")
def api_plans():
    try:
        return jsonify({"ok": True, "plans": db.get_plans(active_only=False)})
    except Exception:
        logger.exception("Failed to fetch plans")
        return jsonify({"ok": False, "error": "internal_error"}), 500


@bp.route("/logs")
def api_logs():
    limit, error = _parse_query_int(
        "limit",
        default=30,
        minimum=1,
        maximum=config.MAX_QUERY_LIMIT,
    )
    if error:
        return jsonify({"ok": False, "error": "invalid_limit", "details": error}), 400
    try:
        return jsonify(core.get_recent_logs(limit=limit))
    except Exception:
        logger.exception("Failed to fetch logs")
        return jsonify({
            "ok": False,
            "error": "internal_error",
            "details": "Could not fetch logs.",
        }), 500


@bp.route("/transactions/recent")
def api_recent_transactions():
    limit, error = _parse_query_int(
        "limit",
        default=15,
        minimum=1,
        maximum=config.MAX_QUERY_LIMIT,
    )
    if error:
        return jsonify({"ok": False, "error": "invalid_limit", "details": error}), 400
    try:
        return jsonify(core.get_recent_transactions(limit=limit))
    except Exception:
        logger.exception("Failed to fetch transactions")
        return jsonify({
            "ok": False,
            "error": "internal_error",
            "details": "Could not fetch transactions.",
        }), 500


@bp.route("/ui/event", methods=["POST"])
def api_ui_event():
    """Recebe eventos do frontend para exibição no console do backend."""
    payload = request.get_json(silent=True) or {}
    category = str(payload.get("category") or "").strip().upper()
    if category == "USUARIO":
        category = Category.USUARIO
    message = str(payload.get("message") or "").strip()
    level = str(payload.get("level") or "info").strip().lower()
    detail = payload.get("payload")

    if not message:
        return jsonify({"ok": False, "error": "empty_message"}), 400
    if len(message) > MAX_UI_EVENT_MESSAGE_CHARS:
        message = message[: MAX_UI_EVENT_MESSAGE_CHARS - 1] + "…"
    if category not in ALLOWED_UI_CATEGORIES:
        return jsonify({"ok": False, "error": "invalid_category"}), 400
    if level not in ALLOWED_UI_LEVELS:
        level = "info"
    if detail is not None and not isinstance(detail, (dict, list, str, int, float, bool)):
        detail = str(detail)

    emit_console_event(category, message, level=level, payload=detail)
    return jsonify({"ok": True}), 200


@bp.route("/nlu/dataset", methods=["GET", "POST"])
def api_nlu_dataset():
    if request.method == "GET":
        try:
            lines = _read_dataset_examples()
            return jsonify({"ok": True, "examples": lines})
        except Exception:
            logger.exception("Failed to load NLU dataset")
            return jsonify({"ok": False, "error": "dataset_load_failed"}), 500

    # POST: append {"text": "...", "intent": "...", "success": true/false}
    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()
    intent = str(payload.get("intent") or "unknown").strip()
    success = bool(payload.get("success", True))
    if not text:
        return jsonify({"ok": False, "error": "empty_text"}), 400
    if intent not in ALLOWED_DATASET_INTENTS:
        return jsonify({"ok": False, "error": "invalid_intent"}), 400

    try:
        stored = _append_nlu_example(text, intent, success)
        return jsonify({"ok": True, "stored": bool(stored)}), 200
    except Exception:
        logger.exception("Failed to append to NLU dataset")
        return jsonify({"ok": False, "error": "dataset_append_failed"}), 500


@bp.route("/nlu/retrain", methods=["POST"])
def api_nlu_retrain():
    """Retrain the NLU model using the persisted dataset plus seed examples."""
    try:
        with DATASET_LOCK:
            compacted = _read_dataset_examples()
            _write_dataset_examples(compacted)
            dataset = list(INTENT_DATA)
            dataset.extend((item["text"], item["intent"]) for item in compacted)
            model = refresh_model(dataset)
        count = len(getattr(model, "train_texts", []) or [])
        logger.info(
            "NLU retrained with %d samples (seed=%d, dataset=%d)",
            count,
            len(INTENT_DATA),
            len(compacted),
        )
        return jsonify({"ok": True, "count": count, "dataset_count": len(compacted)}), 200
    except Exception:
        logger.exception("Failed to retrain NLU model from dataset")
        return jsonify({"ok": False, "error": "retrain_failed"}), 500


def _raise_if_audio_too_large(size_bytes: int):
    if size_bytes > int(config.MAX_AUDIO_UPLOAD_BYTES):
        raise AudioPayloadError(
            error="audio_too_large",
            details=(
                f"Audio payload excede o limite de {config.MAX_AUDIO_UPLOAD_BYTES} bytes."
            ),
            status_code=413,
        )


def _segment_duration_seconds(segment: AudioSegment) -> Optional[float]:
    pcm_data = getattr(segment, "_pcm_data", None)
    frame_rate = getattr(segment, "frame_rate", None)
    channels = getattr(segment, "channels", None)
    sample_width = getattr(segment, "sample_width", None)
    if not isinstance(pcm_data, (bytes, bytearray)):
        return None
    try:
        frame_rate_value = int(frame_rate)
        channels_value = int(channels)
        sample_width_value = int(sample_width)
        if frame_rate_value <= 0 or channels_value <= 0 or sample_width_value <= 0:
            return None
        frame_size = channels_value * sample_width_value
        if frame_size <= 0:
            return None
        frame_count = len(pcm_data) / frame_size
        return frame_count / frame_rate_value
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _extract_audio_payload(req) -> tuple[Optional[bytes], Optional[str]]:
    """Accept raw body or multipart FormData('audio'). Returns (bytes, format_hint)."""
    content_length = req.content_length
    if content_length is not None:
        _raise_if_audio_too_large(int(content_length))

    file_storage = req.files.get("audio")
    if file_storage:
        content = file_storage.read()
        _raise_if_audio_too_large(len(content))
        fmt_hint = _infer_format(file_storage.filename, file_storage.mimetype)
        return content, fmt_hint

    data = req.get_data()
    if not data:
        return None, None
    _raise_if_audio_too_large(len(data))

    fmt_hint = _infer_format(None, req.headers.get("Content-Type"))
    return data, fmt_hint


def _infer_format(filename: Optional[str], content_type: Optional[str]) -> Optional[str]:
    """Best-effort guess for ffmpeg decoder."""
    if content_type:
        lowered = content_type.lower()
        if "webm" in lowered:
            return "webm"
        if "ogg" in lowered:
            return "ogg"
        if "wav" in lowered or "x-wav" in lowered:
            return "wav"
        if "mpeg" in lowered or "mp3" in lowered:
            return "mp3"
        if "mp4" in lowered or "aac" in lowered or "3gpp" in lowered:
            return "mp4"

    if filename:
        ext = os.path.splitext(filename)[1].lower().lstrip(".")
        if ext:
            return ext
    return None


def _sniff_audio_format(content: bytes) -> Optional[str]:
    """Best-effort format sniffing from magic bytes."""
    if not content:
        return None
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE":
        return "wav"
    if content.startswith(b"OggS"):
        return "ogg"
    if len(content) >= 4 and content[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if len(content) >= 12 and content[4:8] == b"ftyp":
        return "mp4"
    if content.startswith(b"ID3") or (len(content) >= 2 and content[:2] == b"\xff\xfb"):
        return "mp3"
    return None


def _decode_error_message(fmt: str, exc: Exception) -> str:
    detail = str(exc or "").lower()
    if isinstance(exc, FileNotFoundError):
        return (
            f"Decoder could not parse audio ({fmt}). Missing ffmpeg in PATH for compressed audio formats."
        )
    if "ffmpeg" in detail and ("not found" in detail or "winerror 2" in detail):
        return (
            f"Decoder could not parse audio ({fmt}). Missing ffmpeg in PATH for compressed audio formats."
        )
    return f"Decoder could not parse audio ({fmt})"


def _to_wav_16k_mono(content: bytes, fmt_hint: Optional[str]) -> str:
    """Convert uploaded audio to a temp WAV mono 16k, returning the file path."""
    if not content or len(content) < 1500:
        raise AudioPayloadError(
            error="invalid_audio",
            details="Audio payload is empty or too short.",
            status_code=400,
        )

    fmt = _sniff_audio_format(content) or fmt_hint or "wav"

    def _decode(preferred_fmt: Optional[str]):
        return AudioSegment.from_file(io.BytesIO(content), format=preferred_fmt)

    segment = None
    decode_error = None
    attempted_formats = []
    for preferred_fmt in (fmt, None):
        if preferred_fmt in attempted_formats:
            continue
        attempted_formats.append(preferred_fmt)
        try:
            segment = _decode(preferred_fmt)
            break
        except (CouldntDecodeError, FileNotFoundError) as exc:
            decode_error = exc
        except Exception as exc:
            decode_error = exc

    if segment is None:
        raise AudioPayloadError(
            error="invalid_audio",
            details=_decode_error_message(fmt, decode_error or RuntimeError("unknown")),
            status_code=400,
        ) from decode_error

    segment = segment.set_channels(1).set_frame_rate(16000).set_sample_width(2)

    duration_seconds = _segment_duration_seconds(segment)
    if duration_seconds is not None and duration_seconds > float(config.MAX_AUDIO_DURATION_SECONDS):
        raise AudioPayloadError(
            error="audio_too_long",
            details=(
                f"Audio duration exceeds {config.MAX_AUDIO_DURATION_SECONDS:.1f} seconds."
            ),
            status_code=413,
        )

    # Normalize if too quiet
    try:
        if segment.dBFS < -20.0:
            segment = segment.apply_gain(-20.0 - segment.dBFS)
    except Exception:
        pass

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
        segment.export(temp_file, format="wav")
        return temp_file.name


def _maybe_save_upload(path: str) -> None:
    """Optionally copy the converted WAV to a debug folder for inspection."""
    save_flag = os.environ.get("SAVE_UPLOADED_WAV")
    if not save_flag:
        return

    try:
        default_dir = os.path.join(config.BASE_DIR, "debug_audio")
        dbg_dir = (
            default_dir
            if save_flag.strip().lower() in {"1", "true", "yes", "on"}
            else os.path.abspath(save_flag)
        )
        os.makedirs(dbg_dir, exist_ok=True)
        stamp = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%S%f")
        dest = os.path.join(dbg_dir, f"uploaded_{stamp}.wav")
        shutil.copy2(path, dest)
        logger.info("Saved uploaded WAV for debugging: %s", dest)
    except Exception:
        logger.exception("Failed to save uploaded WAV for debugging")


def _is_silence(path: str, silence_threshold_dbfs: float = -48.0) -> bool:
    """Detect if audio is essentially silent."""
    try:
        audio = AudioSegment.from_file(path)
        return audio.dBFS < silence_threshold_dbfs
    except Exception:
        return False


def _read_dataset_examples() -> list[dict]:
    with DATASET_LOCK:
        if not os.path.exists(DATASET_PATH):
            return []
        examples = []
        with open(DATASET_PATH, "r", encoding="utf-8") as fh:
            for line in fh:
                line = (line or "").strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    examples.append(item)
        return _compact_dataset_examples(examples)


def _write_dataset_examples(examples: list[dict]):
    with DATASET_LOCK:
        os.makedirs(os.path.dirname(DATASET_PATH), exist_ok=True)
        with open(DATASET_PATH, "w", encoding="utf-8") as fh:
            for item in examples:
                fh.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")


def _compact_dataset_examples(examples: list[dict]) -> list[dict]:
    dedup: dict[tuple[str, str], dict] = {}
    ordered_keys: list[tuple[str, str]] = []

    for item in examples:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        intent = str(item.get("intent") or "unknown").strip()
        success = bool(item.get("success", True))

        if not text or intent == "unknown" or not success:
            continue
        if intent not in ALLOWED_DATASET_INTENTS:
            continue
        if not nlu.is_ptbr_text(text):
            continue
        try:
            corrected_intent = core.rule_based_intent(text, default=intent)
        except Exception:
            corrected_intent = intent
        if corrected_intent and corrected_intent in ALLOWED_DATASET_INTENTS:
            intent = corrected_intent

        key = (text.lower(), intent)
        payload = {"text": text, "intent": intent, "success": True}
        if key not in dedup:
            ordered_keys.append(key)
        dedup[key] = payload

    compacted = [dedup[key] for key in ordered_keys if key in dedup]
    if len(compacted) > DATASET_MAX_EXAMPLES:
        compacted = compacted[-DATASET_MAX_EXAMPLES:]
    return compacted


def _append_nlu_example(text: str, intent: Optional[str], success: bool) -> bool:
    text = (text or "").strip()
    intent = (intent or "unknown").strip()
    if not text or intent == "unknown" or not success:
        return False
    if intent not in ALLOWED_DATASET_INTENTS:
        return False
    if not nlu.is_ptbr_text(text):
        return False
    try:
        with DATASET_LOCK:
            examples = _read_dataset_examples()
            examples.append({"text": text, "intent": intent, "success": True})
            examples = _compact_dataset_examples(examples)
            _write_dataset_examples(examples)
        return True
    except Exception:
        logger.exception("Failed to append NLU example")
        return False


def _parse_positive_amount(value, field_name: str):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None, f"Parâmetro '{field_name}' deve ser numérico."
    if not math.isfinite(amount):
        return None, f"Parâmetro '{field_name}' deve ser um número finito."
    if amount <= 0:
        return None, f"Parâmetro '{field_name}' deve ser maior que zero."
    return amount, None


def _parse_optional_iso_date(value, field_name: str):
    if value is None:
        return None, None
    raw = str(value).strip()
    if not raw:
        return None, None
    try:
        datetime.date.fromisoformat(raw)
    except ValueError:
        return None, f"Parâmetro '{field_name}' deve estar no formato YYYY-MM-DD."
    return raw, None


def _parse_query_int(name: str, default: int, minimum: int, maximum: int):
    raw = request.args.get(name, None)
    if raw is None or str(raw).strip() == "":
        return default, None

    try:
        value = int(str(raw).strip())
    except ValueError:
        return None, f"Parâmetro '{name}' deve ser inteiro."

    if value < minimum or value > maximum:
        return None, (
            f"Parâmetro '{name}' fora do intervalo permitido "
            f"({minimum}..{maximum})."
        )
    return value, None
