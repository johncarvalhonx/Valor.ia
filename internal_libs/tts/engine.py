import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class Voice:
    id: str
    name: str


class Engine:
    """Subset of pyttsx3.Engine used by this workspace."""

    def __init__(self):
        self._backend = _select_backend()
        self._rate = 160
        self._volume = 1.0
        self._voice: Optional[str] = None
        self._queue: List[Tuple[str, str]] = []

    def getProperty(self, name: str):
        key = (name or "").strip().lower()
        if key == "voices":
            return self._backend.list_voices()
        if key == "voice":
            return self._voice
        if key == "rate":
            return self._rate
        if key == "volume":
            return self._volume
        return None

    def setProperty(self, name: str, value):
        key = (name or "").strip().lower()
        if key == "voice":
            self._voice = str(value) if value else None
        elif key == "rate":
            self._rate = int(value)
        elif key == "volume":
            self._volume = float(value)

    def save_to_file(self, text: str, path: str):
        if not text:
            raise ValueError("Text for synthesis is empty.")
        if not path:
            raise ValueError("Output path is empty.")
        self._queue.append((text, path))

    def runAndWait(self):
        for text, path in self._queue:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            self._backend.synthesize(
                text=text,
                path=path,
                voice=self._voice,
                rate=self._rate,
                volume=self._volume,
            )
        self._queue.clear()


def init():
    return Engine()


class _Backend:
    def list_voices(self) -> List[Voice]:
        return [Voice(id="default", name="Default")]

    def synthesize(
        self,
        text: str,
        path: str,
        voice: Optional[str],
        rate: int,
        volume: float,
    ) -> None:
        raise NotImplementedError


class _WindowsSystemSpeechBackend(_Backend):
    def __init__(self):
        self._cached_voices: Optional[List[Voice]] = None

    def list_voices(self) -> List[Voice]:
        if self._cached_voices is not None:
            return list(self._cached_voices)
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$voices = $s.GetInstalledVoices() | ForEach-Object { "
            "[PSCustomObject]@{ id = $_.VoiceInfo.Name; name = $_.VoiceInfo.Name } }; "
            "$s.Dispose(); "
            "$voices | ConvertTo-Json -Compress"
        )
        proc = _run_powershell_command(script)
        raw = (proc.stdout or "").strip()
        voices: List[Voice] = []
        if raw:
            data = json.loads(raw)
            if isinstance(data, dict):
                data = [data]
            for item in data:
                voice_id = str(item.get("id") or item.get("name") or "default")
                name = str(item.get("name") or voice_id)
                voices.append(Voice(id=voice_id, name=name))
        if not voices:
            voices = [Voice(id="default", name="Default")]
        self._cached_voices = voices
        return list(voices)

    def synthesize(
        self,
        text: str,
        path: str,
        voice: Optional[str],
        rate: int,
        volume: float,
    ) -> None:
        safe_rate = _map_rate_to_system_speech(rate)
        safe_volume = _clamp(int(round(float(volume) * 100.0)), 0, 100)

        script = (
            "param([string]$Text,[string]$Path,[string]$Voice,[int]$Rate,[int]$Volume)\n"
            "Add-Type -AssemblyName System.Speech\n"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
            "if ($Voice) { try { $s.SelectVoice($Voice) } catch { } }\n"
            "$s.Rate = $Rate\n"
            "$s.Volume = $Volume\n"
            "$s.SetOutputToWaveFile($Path)\n"
            "$s.Speak($Text)\n"
            "$s.Dispose()\n"
        )

        with tempfile.NamedTemporaryFile(
            prefix="tts_engine_",
            suffix=".ps1",
            delete=False,
            mode="w",
            encoding="utf-8",
        ) as handle:
            script_path = handle.name
            handle.write(script)

        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    script_path,
                    text,
                    path,
                    voice or "",
                    str(safe_rate),
                    str(safe_volume),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
        finally:
            try:
                os.remove(script_path)
            except OSError:
                pass

        if proc.returncode != 0:
            details = (proc.stderr or proc.stdout or "Unknown TTS error").strip()
            raise RuntimeError(f"System.Speech synthesis failed: {details}")


class _UnsupportedBackend(_Backend):
    def synthesize(
        self,
        text: str,
        path: str,
        voice: Optional[str],
        rate: int,
        volume: float,
    ) -> None:
        raise RuntimeError("No local TTS backend is available for this platform.")


class _PosixCommandBackend(_Backend):
    def synthesize(
        self,
        text: str,
        path: str,
        voice: Optional[str],
        rate: int,
        volume: float,
    ) -> None:
        if shutil.which("espeak"):
            cmd = [
                "espeak",
                "-w",
                path,
                "-s",
                str(_clamp(int(rate), 80, 400)),
                "-a",
                str(_clamp(int(round(float(volume) * 200.0)), 0, 200)),
            ]
            if voice:
                cmd.extend(["-v", voice])
            cmd.append(text)
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                details = (proc.stderr or proc.stdout or "Unknown espeak error").strip()
                raise RuntimeError(f"espeak synthesis failed: {details}")
            return

        if shutil.which("say") and shutil.which("afconvert"):
            with tempfile.TemporaryDirectory(prefix="tts_say_") as temp_dir:
                temp_aiff = os.path.join(temp_dir, "speech.aiff")
                say_cmd = ["say", "-o", temp_aiff, "-r", str(_clamp(int(rate), 80, 400))]
                if voice:
                    say_cmd.extend(["-v", voice])
                say_cmd.append(text)
                proc_say = subprocess.run(
                    say_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                if proc_say.returncode != 0:
                    details = (proc_say.stderr or proc_say.stdout or "Unknown say error").strip()
                    raise RuntimeError(f"say synthesis failed: {details}")

                proc_convert = subprocess.run(
                    ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", temp_aiff, path],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                if proc_convert.returncode != 0:
                    details = (
                        proc_convert.stderr or proc_convert.stdout or "Unknown afconvert error"
                    ).strip()
                    raise RuntimeError(f"afconvert failed: {details}")
                return

        raise RuntimeError("No supported POSIX TTS command found (espeak or say+afconvert).")


def _select_backend() -> _Backend:
    if os.name == "nt":
        return _WindowsSystemSpeechBackend()
    if os.name == "posix":
        return _PosixCommandBackend()
    return _UnsupportedBackend()


def _map_rate_to_system_speech(rate: int) -> int:
    # pyttsx3 uses words-per-minute style values; System.Speech expects [-10..10].
    return _clamp(int(round((int(rate) - 160) / 12.0)), -10, 10)


def _clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, value))


def _run_powershell_command(script: str):
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        details = (proc.stderr or proc.stdout or "Unknown powershell error").strip()
        raise RuntimeError(f"PowerShell execution failed: {details}")
    return proc
