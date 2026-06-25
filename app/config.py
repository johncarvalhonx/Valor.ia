import logging
import os

logger = logging.getLogger("voice_finance.config")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, "models")

DB_PATH = os.path.join(BASE_DIR, "finance.db")
TTS_OUTPUT_DIR = os.path.join(BASE_DIR, "tts_output")
NLU_MODEL_PATH = os.getenv(
    "NLU_MODEL_PATH",
    os.path.join(MODELS_DIR, "nlu_model.json"),
)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    normalized = str(raw).strip().lower()
    return normalized in {"1", "true", "yes", "on"}


def _env_int(
    name: str,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        value = int(default)
    else:
        try:
            value = int(str(raw).strip())
        except ValueError:
            logger.warning("Invalid integer for %s=%r; using default=%s", name, raw, default)
            value = int(default)

    if minimum is not None:
        value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


def _env_float(
    name: str,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        value = float(default)
    else:
        try:
            value = float(str(raw).strip())
        except ValueError:
            logger.warning("Invalid float for %s=%r; using default=%s", name, raw, default)
            value = float(default)

    if minimum is not None:
        value = max(value, minimum)
    if maximum is not None:
        value = min(value, maximum)
    return value


def _env_csv(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    if raw is None:
        return []
    values = []
    for item in str(raw).split(","):
        cleaned = item.strip()
        if cleaned:
            values.append(cleaned)
    return values


AI_ALERT_LIMIT = _env_int("AI_ALERT_LIMIT", 6, minimum=1, maximum=20)
AI_TIPS_LIMIT = _env_int("AI_TIPS_LIMIT", 5, minimum=1, maximum=20)
FORECAST_MIN_CONFIDENCE = _env_float(
    "FORECAST_MIN_CONFIDENCE",
    0.80,
    minimum=0.0,
    maximum=0.99,
)

# Configuracao opcional do Vosk (STT offline)
VOSK_MODEL_DIR = os.getenv("VOSK_MODEL_DIR", os.path.join(BASE_DIR, "vosk-model-pt"))
USE_VOSK = _env_bool("USE_VOSK", default=False)
VOSK_GRAMMAR_PATH = os.getenv("VOSK_GRAMMAR_PATH", "").strip()
VOSK_ENABLE_WORD_CONFIDENCE = _env_bool("VOSK_ENABLE_WORD_CONFIDENCE", default=True)

TTS_VOICE_HINT = os.getenv("TTS_VOICE_HINT", "").lower().strip()
TTS_RATE = _env_int("TTS_RATE", 160, minimum=80, maximum=260)
TTS_VOLUME = _env_float("TTS_VOLUME", 1.0, minimum=0.1, maximum=1.0)
TTS_ENGINE = os.getenv("TTS_ENGINE", "auto").strip().lower() or "auto"
if TTS_ENGINE not in {"auto", "edge", "local"}:
    logger.warning("Invalid TTS_ENGINE=%r; falling back to 'auto'.", TTS_ENGINE)
    TTS_ENGINE = "auto"
TTS_EDGE_VOICE = os.getenv("TTS_EDGE_VOICE", "pt-BR-FranciscaNeural").strip() or "pt-BR-FranciscaNeural"
TTS_EDGE_RATE = os.getenv("TTS_EDGE_RATE", "").strip()
TTS_EDGE_VOLUME = os.getenv("TTS_EDGE_VOLUME", "").strip()
TTS_EDGE_PITCH = os.getenv("TTS_EDGE_PITCH", "").strip()
TTS_EDGE_TIMEOUT_SECONDS = _env_float("TTS_EDGE_TIMEOUT_SECONDS", 25.0, minimum=5.0, maximum=120.0)

# API/runtime guards
MAX_COMMAND_CHARS = _env_int("MAX_COMMAND_CHARS", 500, minimum=32, maximum=5000)
MAX_QUERY_LIMIT = _env_int("MAX_QUERY_LIMIT", 200, minimum=5, maximum=1000)
MAX_PLANNER_MONTHS = _env_int("MAX_PLANNER_MONTHS", 60, minimum=1, maximum=240)
DEFAULT_API_HOST = os.getenv("DEFAULT_API_HOST", "127.0.0.1").strip() or "127.0.0.1"
DEFAULT_API_PORT = _env_int("DEFAULT_API_PORT", 5005, minimum=1, maximum=65535)

API_ADMIN_TOKEN = os.getenv("API_ADMIN_TOKEN", "").strip()
ENABLE_NLU_ADMIN_ENDPOINTS = _env_bool("ENABLE_NLU_ADMIN_ENDPOINTS", default=False)

MAX_AUDIO_UPLOAD_BYTES = _env_int(
    "MAX_AUDIO_UPLOAD_BYTES",
    8 * 1024 * 1024,
    minimum=64 * 1024,
    maximum=64 * 1024 * 1024,
)
MAX_AUDIO_DURATION_SECONDS = _env_float(
    "MAX_AUDIO_DURATION_SECONDS",
    45.0,
    minimum=1.0,
    maximum=300.0,
)
AUDIO_DECODE_TIMEOUT_SECONDS = _env_float(
    "AUDIO_DECODE_TIMEOUT_SECONDS",
    15.0,
    minimum=2.0,
    maximum=120.0,
)

API_CORS_ALLOWED_ORIGINS = _env_csv(
    "API_CORS_ALLOWED_ORIGINS",
    "http://127.0.0.1:5005,http://localhost:5005",
)
if not API_CORS_ALLOWED_ORIGINS:
    API_CORS_ALLOWED_ORIGINS = ["http://127.0.0.1:5005", "http://localhost:5005"]

# Numeric understanding / guardrails
ENABLE_NUMERIC_GUARDRAIL = _env_bool("ENABLE_NUMERIC_GUARDRAIL", default=False)
NUMERIC_PARSE_CONFIDENCE_THRESHOLD = _env_float(
    "NUMERIC_PARSE_CONFIDENCE_THRESHOLD",
    0.76,
    minimum=0.0,
    maximum=1.0,
)
STT_CONFIDENCE_THRESHOLD = _env_float(
    "STT_CONFIDENCE_THRESHOLD",
    0.62,
    minimum=0.0,
    maximum=1.0,
)
CONFIRMATION_TTL_SECONDS = _env_int(
    "CONFIRMATION_TTL_SECONDS",
    180,
    minimum=30,
    maximum=1800,
)
NUMERIC_MAX_CANDIDATES = _env_int("NUMERIC_MAX_CANDIDATES", 4, minimum=1, maximum=10)


def validate_startup_config() -> dict:
    """Validate and prepare local runtime paths, returning warnings/errors."""
    warnings = []
    errors = []

    for path in (os.path.dirname(DB_PATH), TTS_OUTPUT_DIR, os.path.dirname(NLU_MODEL_PATH)):
        try:
            if path:
                os.makedirs(path, exist_ok=True)
        except OSError as exc:
            errors.append(f"Could not create runtime directory {path!r}: {exc}")

    if USE_VOSK and not os.path.isdir(VOSK_MODEL_DIR):
        warnings.append(
            "USE_VOSK=1, mas o diretorio do modelo nao foi encontrado. "
            "O STT sera desativado ate o caminho ficar valido."
        )
    if VOSK_GRAMMAR_PATH and not os.path.isfile(VOSK_GRAMMAR_PATH):
        warnings.append(
            "VOSK_GRAMMAR_PATH definido, mas o arquivo nao foi encontrado. "
            "A gramatica restrita nao sera aplicada."
        )
    if ENABLE_NLU_ADMIN_ENDPOINTS and not API_ADMIN_TOKEN:
        errors.append(
            "ENABLE_NLU_ADMIN_ENDPOINTS=1, mas API_ADMIN_TOKEN nao foi definido. "
            "Defina um token admin para liberar /api/nlu/*."
        )
    if "*" in API_CORS_ALLOWED_ORIGINS:
        warnings.append(
            "API_CORS_ALLOWED_ORIGINS contem '*'. Restrinja origens em ambiente de producao."
        )

    return {
        "warnings": warnings,
        "errors": errors,
        "settings": {
            "db_path": DB_PATH,
            "tts_output_dir": TTS_OUTPUT_DIR,
            "nlu_model_path": NLU_MODEL_PATH,
            "use_vosk": USE_VOSK,
            "vosk_model_dir": VOSK_MODEL_DIR,
            "forecast_min_confidence": FORECAST_MIN_CONFIDENCE,
            "max_command_chars": MAX_COMMAND_CHARS,
            "max_query_limit": MAX_QUERY_LIMIT,
            "max_planner_months": MAX_PLANNER_MONTHS,
            "default_api_host": DEFAULT_API_HOST,
            "default_api_port": DEFAULT_API_PORT,
            "api_cors_allowed_origins": API_CORS_ALLOWED_ORIGINS,
            "max_audio_upload_bytes": MAX_AUDIO_UPLOAD_BYTES,
            "max_audio_duration_seconds": MAX_AUDIO_DURATION_SECONDS,
            "audio_decode_timeout_seconds": AUDIO_DECODE_TIMEOUT_SECONDS,
            "tts_engine": TTS_ENGINE,
            "tts_edge_voice": TTS_EDGE_VOICE,
            "tts_edge_timeout_seconds": TTS_EDGE_TIMEOUT_SECONDS,
            "enable_nlu_admin_endpoints": ENABLE_NLU_ADMIN_ENDPOINTS,
            "vosk_grammar_path": VOSK_GRAMMAR_PATH,
            "vosk_enable_word_confidence": VOSK_ENABLE_WORD_CONFIDENCE,
            "enable_numeric_guardrail": ENABLE_NUMERIC_GUARDRAIL,
            "numeric_parse_confidence_threshold": NUMERIC_PARSE_CONFIDENCE_THRESHOLD,
            "stt_confidence_threshold": STT_CONFIDENCE_THRESHOLD,
            "confirmation_ttl_seconds": CONFIRMATION_TTL_SECONDS,
            "numeric_max_candidates": NUMERIC_MAX_CANDIDATES,
        },
    }
