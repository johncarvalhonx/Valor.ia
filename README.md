# Valor.ia (Workspace)

Aplicacao local para comandos financeiros por texto/voz, com painel web, API e
armazenamento em SQLite.

> Criado e desenvolvido por **Joao Carvalho**.

## Requisitos

- Python 3.11+ (recomendado)
- Windows (para `run.bat`) ou shell compativel com Python
- Dependencias de `requirements.txt`

## Dependencias externas atuais

- `flask` (framework web)
- `vosk` (ASR offline, opcional via `USE_VOSK=1`)
- `edge-tts` (TTS neural da Microsoft, com fallback local)
- `pytest` (somente testes)

As antigas dependencias `flask-cors`, `pydub` e `pyttsx3` foram substituidas
por implementacoes locais em `internal_libs/`, com camadas de compatibilidade.

## Setup rapido

```powershell
python -m venv .venv
.venv\Scripts\Activate
pip install --upgrade pip
pip install -r requirements.txt
```

## Modelo de voz VOSK (necessario para comandos por voz)

O modelo de reconhecimento de voz pt-BR **nao** acompanha este repositorio
(arquivo muito grande). Para usar entrada por voz (`USE_VOSK=1`), baixe o
modelo e extraia na raiz do projeto com o nome `vosk-model-pt`:

1. Baixe um modelo pt-BR em https://alphacephei.com/vosk/models
   (por exemplo `vosk-model-small-pt-0.3`).
2. Extraia o conteudo de modo que exista a pasta `vosk-model-pt/` na raiz do
   projeto, contendo subpastas como `am/`, `conf/`, `graph/`, etc.
3. Estrutura final esperada:

   ```
   FINAL/
     vosk-model-pt/
       am/
       conf/
       graph/
       ...
   ```

Sem o modelo, o app continua funcionando normalmente por **texto**; apenas a
entrada por **voz (STT)** fica indisponivel.

## Execucao

### Opcao 1 (recomendada no Windows)

Duplo clique em `run.bat` (raiz do projeto), ou:

```powershell
.\run.bat
```

### Opcao 2 (manual)

```powershell
$env:USE_VOSK='1'
$env:VOSK_MODEL_DIR="$PWD\vosk-model-pt"
python -m app.main --host 127.0.0.1 --port 5005
```

## Endpoints principais

- `GET /` UI web
- `GET /mobile` UI mobile otimizada
- `POST /api/text` comando textual
- `POST /api/audio` comando de voz
- `GET /api/summary` resumo financeiro
- `GET /api/planner?months=1` planejamento

## Primeiros comandos (exemplos)

Copie e envie no campo de comando da interface:

- `qual meu saldo`
- `adicionar despesa de 120 em mercado`
- `adicionar receita de 2500`
- `mostrar planejamento financeiro`
- `simular 6 meses`
- `criar meta viagem de 5000`
- `mostrar alertas`

## Testes

```powershell
python -m pytest -q
```

## Confiabilidade numerica (STT + NLU)

- Parser deterministico PT-BR para numeros/valores: `app/number_normalizer_ptbr.py`
- Guardrail de confirmacao para valores ambiguos/baixa confianca
- Rastreabilidade com `correlation_id` e logs estruturados por etapa

Relatorio tecnico:

- `docs/numeric_understanding_hardening.md`

Harness "antes vs depois":

```powershell
python tools/evaluate_numeric_pipeline.py
```

Arquivos gerados:
- `logs/numeric_eval_report.json`
- `docs/numeric_reliability_report.md`

## Observacoes operacionais

- Validacoes de configuracao sao executadas na inicializacao.
- Em Windows, se existir `sql/sqlite3.dll`, o app tenta usar essa DLL antes do
  SQLite padrao do Python (override opcional via `SQLITE_DLL_PATH`).
- O arquivo `sql/sqlite3.def` e apenas de build/link e nao e usado em runtime.
- STT e TTS possuem fallback para evitar queda total da API quando houver
  falhas parciais.
- Configuracao de TTS:
  - `TTS_ENGINE=auto|edge|local` (padrao: `auto`)
  - `TTS_EDGE_VOICE` (padrao: `pt-BR-FranciscaNeural`)
  - `TTS_EDGE_RATE`, `TTS_EDGE_VOLUME`, `TTS_EDGE_PITCH` (opcionais)
  - `TTS_EDGE_TIMEOUT_SECONDS`
- Se o frontend for servido em outra origem/porta, defina a base da API com
  `VALORIA_API_BASE_URL` (quando renderizado pelo Flask) ou
  `window.__VALORIA_API_BASE__ = "http://127.0.0.1:5005"` no cliente.
- Audio nao-WAV pode precisar de `ffmpeg` no PATH para decodificacao local.
- Limites de entrada podem ser ajustados por variavel de ambiente:
  - `MAX_COMMAND_CHARS`
  - `MAX_QUERY_LIMIT`
  - `MAX_PLANNER_MONTHS`
  - `MAX_AUDIO_UPLOAD_BYTES`
  - `MAX_AUDIO_DURATION_SECONDS`
  - `AUDIO_DECODE_TIMEOUT_SECONDS`
- Seguranca da API:
  - `API_CORS_ALLOWED_ORIGINS` (origens permitidas separadas por virgula)
  - `ENABLE_NLU_ADMIN_ENDPOINTS` e `API_ADMIN_TOKEN` para liberar `/api/nlu/*`

## Creditos

- **Autor / Desenvolvimento / Design:** Joao Carvalho
- **Projeto:** Valor.ia - Assistente financeiro pessoal com IA
- **Stack:** Python, Flask, SQLite, Vanilla JS, Vosk (STT), Edge-TTS

(c) Joao Carvalho. Todos os direitos reservados.
