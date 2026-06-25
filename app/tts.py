import asyncio
import importlib.util
import logging
import multiprocessing as mp
import os
import sys
import uuid
from typing import Callable, Tuple

from .config import (
    TTS_EDGE_PITCH,
    TTS_EDGE_RATE,
    TTS_EDGE_TIMEOUT_SECONDS,
    TTS_EDGE_VOICE,
    TTS_EDGE_VOLUME,
    TTS_ENGINE,
    TTS_OUTPUT_DIR,
    TTS_RATE,
    TTS_VOICE_HINT,
    TTS_VOLUME,
)

logger = logging.getLogger("voice_finance.tts")
_daemon_fallback_warned = False


def _edge_tts_available() -> bool:
    try:
        return importlib.util.find_spec("edge_tts") is not None
    except Exception:
        return False


def _map_rate_to_edge_percent(rate: int) -> str:
    # 160 (default local) ~= 0% in edge-tts.
    delta = int(round((int(rate) - 160) * 100.0 / 160.0))
    delta = max(-60, min(80, delta))
    return f"{'+' if delta >= 0 else ''}{delta}%"


def _map_volume_to_edge_percent(volume: float) -> str:
    delta = int(round((float(volume) - 1.0) * 100.0))
    delta = max(-90, min(100, delta))
    return f"{'+' if delta >= 0 else ''}{delta}%"


def _cleanup_file(path: str):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        logger.debug("Unable to remove partial TTS file: %s", path)


def _run_worker_isolated(worker: Callable, args: tuple, timeout: float, label: str):
    main_module = sys.modules.get("__main__")
    main_file = str(getattr(main_module, "__file__", "") or "").strip()
    if not main_file or main_file.startswith("<"):
        logger.debug("Running %s inline because __main__ has no valid file path.", label)
        worker(*args)
        return

    # Try to spawn a separate process to avoid blocking the Flask worker.
    # Some environments (server frameworks, test runners) mark the current
    # process as daemonic which prevents creating child processes. In that
    # case, fall back to running the TTS worker inline.
    try:
        ctx = mp.get_context("spawn")
        proc = ctx.Process(target=worker, args=args)
        proc.start()
        proc.join(timeout)

        if proc.is_alive():
            proc.terminate()
            proc.join()
            raise TimeoutError(f"{label} generation timed out.")

        if proc.exitcode != 0:
            raise RuntimeError(f"{label} worker failed (exit code {proc.exitcode}).")
    except AssertionError:
        global _daemon_fallback_warned
        if not _daemon_fallback_warned:
            logger.warning(
                "Unable to spawn TTS worker (daemonic process). Falling back to inline render."
            )
            _daemon_fallback_warned = True
        else:
            logger.debug("TTS worker spawn blocked by daemonic process; using inline render.")
        worker(*args)


def _pick_local_voice(engine, voice_hint: str):
    hint = (voice_hint or "portuguese").lower().strip()
    selected_voice = None
    for voice in engine.getProperty("voices"):
        name = (voice.name or "").lower()
        voice_id = (voice.id or "").lower()
        if hint and (hint in name or hint in voice_id):
            selected_voice = voice.id
            break
        if not selected_voice and any(
            token in name or token in voice_id
            for token in ("brazil", "portuguese", "pt-br", "pt_br", "pt")
        ):
            selected_voice = voice.id
    return selected_voice


def _render_local_worker_powershell(
    text: str, path: str, voice_hint: str, rate: int, volume: float
) -> None:
    """Gera WAV via PowerShell + System.Speech.

    100% confiavel no Windows porque o PowerShell inicializa COM corretamente
    independente do contexto (subprocess, thread, multiprocessing.spawn, etc).
    Resolve o bug do pyttsx3 que gera WAV mudo quando rodado dentro de um
    subprocess do multiprocessing (caso do Flask em main.py).
    """
    import subprocess

    os.makedirs(TTS_OUTPUT_DIR, exist_ok=True)

    # Escapa aspas simples para string PowerShell entre aspas simples
    safe_text = text.replace("'", "''")
    safe_path = path.replace("'", "''")

    # Mapeamento de rate: pyttsx3 default=160, range tipico 80-260
    # PowerShell Rate: -10 a +10 (0 = velocidade padrao)
    ps_rate = max(-10, min(10, int(round((int(rate) - 160) / 15))))
    ps_volume = max(0, min(100, int(round(float(volume) * 100))))

    hint = (voice_hint or "portuguese").lower()
    want_pt = any(tok in hint for tok in ("portuguese", "pt", "brazil", "maria"))
    select_voice = ""
    if want_pt:
        select_voice = (
            "$v = $s.GetInstalledVoices() | "
            "Where-Object { $_.VoiceInfo.Culture.Name -like 'pt*' "
            "-or $_.VoiceInfo.Name -like '*Maria*' "
            "-or $_.VoiceInfo.Name -like '*Daniel*' } | "
            "Select-Object -First 1; "
            "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
        )

    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{safe_path}'); "
        f"$s.Rate = {ps_rate}; "
        f"$s.Volume = {ps_volume}; "
        + select_voice
        + f"$s.Speak('{safe_text}'); "
        "$s.Dispose()"
    )

    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"PowerShell SAPI falhou (code={result.returncode}): "
            f"{(result.stderr or '').strip()[:300]}"
        )
    if not os.path.exists(path) or os.path.getsize(path) < 100:
        raise RuntimeError("PowerShell SAPI: arquivo WAV nao gerado ou vazio.")


def _render_local_worker_pyttsx3(
    text: str, path: str, voice_hint: str, rate: int, volume: float
) -> None:
    """Fallback via pyttsx3 (Linux/Mac, ou Windows sem PowerShell)."""
    import pyttsx3

    os.makedirs(TTS_OUTPUT_DIR, exist_ok=True)
    engine = pyttsx3.init()
    try:
        selected_voice = _pick_local_voice(engine, voice_hint)
        if selected_voice:
            engine.setProperty("voice", selected_voice)
        engine.setProperty("rate", int(rate))
        engine.setProperty("volume", max(0.1, min(float(volume), 1.0)))
        engine.save_to_file(text, path)
        engine.runAndWait()
    finally:
        try:
            engine.stop()
        except Exception:
            pass


def _render_local_worker(text: str, path: str, voice_hint: str, rate: int, volume: float):
    # No Windows priorizamos PowerShell SAPI — pyttsx3 gera WAV mudo quando
    # roda dentro do subprocess multiprocessing.spawn que hospeda o Flask.
    if sys.platform == "win32":
        try:
            _render_local_worker_powershell(text, path, voice_hint, rate, volume)
            return
        except Exception as exc:
            logger.warning("PowerShell SAPI falhou (%s); caindo para pyttsx3.", exc)
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
    _render_local_worker_pyttsx3(text, path, voice_hint, rate, volume)


def _render_edge_worker(
    text: str,
    path: str,
    voice: str,
    rate: str,
    volume: str,
    pitch: str,
    timeout_seconds: float,
):
    import edge_tts

    async def _runner():
        communicate = edge_tts.Communicate(
            text=text,
            voice=voice,
            rate=rate,
            volume=volume,
            pitch=pitch,
        )
        await communicate.save(path)

    os.makedirs(TTS_OUTPUT_DIR, exist_ok=True)
    asyncio.run(asyncio.wait_for(_runner(), timeout=float(timeout_seconds)))


def _render_with_local(text: str, timeout: float) -> Tuple[str, str]:
    file_id = f"{uuid.uuid4().hex}.wav"
    path = os.path.join(TTS_OUTPUT_DIR, file_id)
    try:
        # Roda inline (sem subprocess "spawn") porque pyttsx3 + SAPI5 no
        # Windows gera WAV com PCM todo zerado quando executado em subprocess.
        # pyttsx3 e rapido o bastante (1-3 s) para nao precisar do
        # isolamento por processo separado.
        _render_local_worker(
            text, path, TTS_VOICE_HINT, int(TTS_RATE), float(TTS_VOLUME)
        )
    except Exception:
        _cleanup_file(path)
        raise
    return file_id, path


def _render_with_edge(text: str, timeout: float) -> Tuple[str, str]:
    if not _edge_tts_available():
        raise RuntimeError("edge_tts module is not installed.")

    file_id = f"{uuid.uuid4().hex}.mp3"
    path = os.path.join(TTS_OUTPUT_DIR, file_id)
    edge_rate = (TTS_EDGE_RATE or "").strip() or _map_rate_to_edge_percent(int(TTS_RATE))
    edge_volume = (TTS_EDGE_VOLUME or "").strip() or _map_volume_to_edge_percent(float(TTS_VOLUME))
    edge_pitch = (TTS_EDGE_PITCH or "").strip() or "+0Hz"
    edge_timeout = max(5.0, min(float(TTS_EDGE_TIMEOUT_SECONDS), float(timeout)))

    try:
        _run_worker_isolated(
            _render_edge_worker,
            (text, path, TTS_EDGE_VOICE, edge_rate, edge_volume, edge_pitch, edge_timeout),
            timeout,
            "Edge TTS",
        )
    except Exception:
        _cleanup_file(path)
        raise
    return file_id, path


def synthesize_to_wav(
    text: str,
    timeout: float = 60.0,
    force_engine: str | None = None,
) -> Tuple[str, str]:
    """
    Gera arquivo de áudio do TTS.

    Mantém nome histórico da função por compatibilidade.
    Retorna (file_id, path), podendo gerar .mp3 (edge-tts) ou .wav (local).

    *force_engine*: se ``"local"`` ou ``"edge"``, ignora ``TTS_ENGINE`` e
    usa o engine especificado.  Útil para garantir formato WAV ao ESP32.
    """
    if not text:
        raise ValueError("Text for TTS is empty.")

    os.makedirs(TTS_OUTPUT_DIR, exist_ok=True)
    safe_timeout = max(5.0, float(timeout))
    engine = (force_engine or TTS_ENGINE or "auto").strip().lower()
    attempts = []
    if engine == "edge":
        attempts = [("edge", _render_with_edge)]
    elif engine == "local":
        attempts = [("local", _render_with_local)]
    else:
        attempts = [("edge", _render_with_edge), ("local", _render_with_local)]

    failures = []
    for label, runner in attempts:
        try:
            file_id, path = runner(text, safe_timeout)
            logger.info("Generated TTS audio via %s at %s", label, path)
            return file_id, path
        except Exception as exc:
            failures.append(f"{label}: {exc}")
            logger.warning("TTS generation via %s failed: %s", label, exc)

    raise RuntimeError("All configured TTS engines failed. " + " | ".join(failures))
