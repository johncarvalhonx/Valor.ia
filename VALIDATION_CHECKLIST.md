# Validation Checklist

## 1) Install / update environment

```powershell
python -m venv .venv
.venv\Scripts\Activate
pip install --upgrade pip
pip install -r requirements.txt
```

## 2) Automated tests

```powershell
python -m pytest -q
```

Expected: all tests pass.

## 3) TTS smoke test (local engine)

```powershell
python -c "from app import tts; fid,path = tts.synthesize_to_wav('teste de voz'); print(fid); print(path)"
```

Expected: print of `<id>.wav` and valid file path in `tts_output/`.

## 4) Audio conversion smoke test (local pydub-compatible layer)

Run a quick script that creates WAV in memory and calls `_to_wav_16k_mono`:

```powershell
@'
import io, math, os, struct, wave
from app.api import _to_wav_16k_mono

buf = io.BytesIO()
with wave.open(buf, "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(8000)
    for i in range(2000):
        sample = int(10000 * math.sin(2 * math.pi * 440 * (i / 8000)))
        wf.writeframesraw(struct.pack("<h", sample))

path = _to_wav_16k_mono(buf.getvalue(), "wav")
print(os.path.exists(path))
os.remove(path)
'@ | python -
```

Expected: `True`.

## 5) Run script validation (`run.bat`)

```powershell
.\run.bat
```

Manual checks:

1. API sobe em `http://0.0.0.0:5005`.
2. `GET /api/summary` responde com JSON.
3. `POST /api/text` processa comando e retorna `reply`.
4. UI (`GET /`) carrega normalmente.

