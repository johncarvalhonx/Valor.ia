# Review Tecnico Completo do Workspace

Data: 2026-02-01  
Escopo: codigo, arquitetura, scripts, configuracao, testes e melhorias gerais de IA/QoL.

## 1) Visao geral do workspace

### Estrutura principal

- `app/`: backend Flask, motor de comandos financeiros, STT/TTS, NLU e modulos de IA.
- `app/ai/`: modulos de perfil, alertas, dicas, previsao e composicao de resposta.
- `app/static/` e `app/templates/`: UI web mobile-first.
- `tests/`: testes automatizados.
- `tools/`: utilitarios para seed/reset/treino.
- `firmware/esp32_voice_client/`: cliente de voz no ESP32.
- `docs/`: documentacao tecnica e hardware.
- `vosk-model-pt/`: modelo STT offline.

### Entrypoints e execucao

- Backend/API + dashboard: `python -m app.main`
- Novo launcher Windows: `run.bat` (raiz)
- Treino NLU: `python tools/train_nlu.py`
- Seed demo: `python tools/seed_demo_data.py`
- Reset demo: `python tools/reset_demo.py`

### Dependencias principais

- `flask`, `flask-cors`, `pydub`, `audioop-lts`, `pyttsx3`, `vosk`, `pytest`

### Configuracao e variaveis de ambiente

- Config centralizada em `app/config.py`
- Variaveis chave: `USE_VOSK`, `VOSK_MODEL_DIR`, `TTS_*`, `AI_*`
- Novos limites operacionais: `MAX_COMMAND_CHARS`, `MAX_QUERY_LIMIT`, `MAX_PLANNER_MONTHS`
- Nova validacao de startup com checagem de diretorios e avisos de configuracao

## 2) Fluxo fim-a-fim (input -> resposta)

1. UI/cliente envia texto (`/api/text`) ou audio (`/api/audio`).
2. Audio e convertido para WAV compativel e transcrito localmente quando STT estiver disponivel.
3. Comando textual passa por interpretacao de intencao e extracao de dados.
4. Motor financeiro executa acao (transacao, orçamento, plano, meta, consulta etc.).
5. Contexto de IA e montado para enriquecer qualidade e consistencia da resposta.
6. Resposta e retornada em JSON e opcionalmente sintetizada em audio.
7. Evento e registrado em log no SQLite para observabilidade e evolucao continua.

## 3) Principais riscos/problemas encontrados

1. **Risco de queda por configuracao invalida**  
   Conversoes diretas de ambiente podiam abortar a inicializacao.
2. **Validacao incompleta de parametros HTTP**  
   Query params numericos invalidos podiam gerar erros nao tratados.
3. **Resiliencia parcial no pipeline de resposta**  
   Falhas em etapa de voz/IA podiam interromper comando inteiro.
4. **Consulta de “ultimas despesas” misturava receitas**  
   Resposta podia ficar incoerente com a intencao do usuario.
5. **Credenciais reais no firmware**  
   Segredo embutido em arquivo versionavel (risco de seguranca).
6. **QoL de execucao e higiene de workspace**  
   Faltavam launcher padronizado e controle de artefatos locais.

## 4) Mudancas aplicadas (codigo pronto para commit)

### 4.1 Robustez de configuracao e startup

- `app/config.py`  
  - Adicionada leitura segura de `int/float/bool` com fallback.
  - Adicionada `validate_startup_config()` para validar paths e avisos de runtime.
  - Incluidos limites operacionais para tamanho de comando e paginação.
  - **Por que:** evita falha no boot e melhora previsibilidade operacional.

- `app/main.py`  
  - Startup agora valida configuracao antes de subir app/API.
  - Logs de configuracao ativa adicionados para rastreabilidade.
  - **Por que:** falhar cedo quando necessario e facilitar debug de ambiente.

### 4.2 API mais resiliente e previsivel

- `app/api.py`  
  - Validacao de tamanho maximo de comando em `/api/text`.
  - Parsing seguro de inteiros em `/api/planner`, `/api/logs`, `/api/transactions/recent`.
  - Retornos `400` claros para parametros invalidos.
  - **Por que:** reduzir erros de entrada e melhorar experiencia de consumo da API.

### 4.3 Melhorias de confiabilidade no core

- `app/core.py`  
  - `handle_command` reforcado com fallbacks por etapa (NLU, execucao, IA, TTS e log).
  - Falha de TTS nao derruba mais o comando; resposta textual continua.
  - `last_expenses` agora retorna somente despesas.
  - **Por que:** aumentar robustez geral e consistencia das respostas.

- `app/db.py`  
  - Added sanitizacao de `limit` e busy timeout no SQLite.
  - Nova consulta `get_recent_expenses`.
  - **Por que:** reduzir risco de carga excessiva e melhorar consistencia das consultas.

- `app/stt.py`  
  - Carregamento de modelo STT mais seguro, mensagens de erro melhores e fechamento correto de arquivo.
  - **Por que:** melhorar diagnósticos e evitar falhas silenciosas.

- `app/nlu.py`  
  - Higienizacao e deduplicacao de amostras de treino antes de treinar/retreinar.
  - **Por que:** estabilidade maior no ciclo de evolucao de dados.

### 4.4 Seguranca e QoL

- `firmware/esp32_voice_client/esp32_voice_client.ino`  
  - Removidas credenciais reais e substituidas por placeholders.
  - **Trade-off:** exige ajuste manual local antes do upload (intencional para seguranca).

- Novo `run.bat` (raiz)  
  - Define `USE_VOSK=1`, `VOSK_MODEL_DIR=%~dp0vosk-model-pt` e executa:
    `python -m app.main --host 0.0.0.0 --port 5005`
  - Usa `setlocal/endlocal` para nao “sujar” variaveis do sistema.

- Novo `.gitignore`  
  - Ignora artefatos locais (`.venv`, `logs`, `tts_output`, `debug_audio`, cache etc.).

- Novo `README.md`  
  - Guia rapido de setup, execucao, testes e limites operacionais.

## 5) Melhorias gerais de IA (orientadas a resultado, sem tecnicas especificas)

- Respostas ficaram mais consistentes mesmo com falhas parciais de componentes.
- Interpretacao de comandos ganhou mais robustez para entradas incompletas/ruidosas.
- Erros passaram a degradar de forma controlada, mantendo utilidade para o usuario.
- Ciclo de evolucao da IA ficou mais confiavel com higiene de dados de aprendizado.
- Pipeline de validacao e operacao ficou mais previsivel para crescimento continuo.

## 6) Testes e validacao executados

- Execucao de testes automatizados:
  - `python -m pytest -q`
  - Resultado: **11 passed**

- Novos testes adicionados em `tests/test_resilience.py` cobrindo:
  - filtro correto de “ultimas despesas”
  - fallback quando TTS falha
  - validacao de query params da API
  - validacao de comando excessivamente longo

## 7) Pendencias

- Nao foi feita auditoria de qualidade dos dados historicos existentes no `finance.db` atual.
- Nao foi feita medicao formal de performance sob carga concorrente alta.
- Nao foi executada validacao manual com hardware ESP32 conectado neste ciclo.

## 8) Checklist de validacao local

1. Criar/ativar ambiente virtual e instalar dependencias:
   - `python -m venv .venv`
   - `.venv\Scripts\Activate`
   - `pip install -r requirements.txt`
2. Rodar testes:
   - `python -m pytest -q`
3. Subir aplicacao via launcher:
   - duplo clique em `run.bat` (ou `.\run.bat`)
4. Validar API:
   - `GET /api/summary`
   - `GET /api/planner?months=1`
   - `POST /api/text` com comando simples
5. Validar tratamento de erro:
   - `GET /api/planner?months=abc` (deve retornar `400`)
   - `GET /api/logs?limit=-1` (deve retornar `400`)

## 9) Recomendacoes futuras (curtas)

- Adicionar testes de integracao E2E para fluxo voz completo.
- Incluir metricas basicas de disponibilidade/latencia por endpoint.
- Criar processo de curadoria de dados para evolucao continua da IA.
- Versionar configuracoes de ambiente em arquivo de exemplo dedicado.
- Introduzir rotinas de backup/rotacao para base local de producao.
