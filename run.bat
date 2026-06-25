@echo off
setlocal

set "USE_VOSK=1"
set "VOSK_MODEL_DIR=%~dp0vosk-model-pt"
set "VOSK_DISABLE_RESCORE=1"
set "VOSK_GRAMMAR_PATH=%~dp0models\vosk_grammar_pt.json"
set "TTS_ENGINE=auto"
set "TTS_EDGE_VOICE=pt-BR-FranciscaNeural"
set "TTS_EDGE_RATE=+0%%"
set "TTS_EDGE_VOLUME=+0%%"
set "TTS_EDGE_PITCH=+0Hz"
set "TTS_RATE=150"

python -m app.main --host 0.0.0.0 --port 5005

endlocal
