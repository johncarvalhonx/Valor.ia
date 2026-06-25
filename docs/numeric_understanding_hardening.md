# Hardening de entendimento numerico (PT-BR)

## Diagnostico do erro ("doze mil" virando "seis mil")

Antes das mudancas, o pipeline tinha 3 pontos fragilizados:

1. **STT sem trilha de confianca**: `app/stt.py` retornava apenas texto final, sem confianca por palavra/segmento.
2. **Parser numerico simples e ambiguo**: `app/core.py::extract_slots`:
   - usava regex basica para numeros;
   - usava parser de palavras limitado;
   - escolhia o maior candidato (`max`) em varios cenarios.
3. **Sem guardrail para dinheiro**: o sistema executava transacoes sem confirmacao mesmo quando havia ambiguidade numerica.

Resultado: discrepancias como `1,200`/`1.200`, palavras parecidas no STT e frases com multiplos numeros podiam causar acao incorreta sem confirmacao.

## O que foi implementado

### 1) Modulo dedicado de parsing numerico PT-BR

- Novo arquivo: `app/number_normalizer_ptbr.py`
- Funcao principal: `parse_ptbr_number(text: str) -> ParseResult`
- `ParseResult` inclui:
  - `value`
  - `confidence` (0..1)
  - `spans`
  - `normalized_text`
  - `warnings`
  - `candidates` (lista de leituras candidatas)

Cobertura:
- dezenas/centenas/milhar/milhao/bilhao
- decimais (`virgula`, `"trinta e quatro e cinquenta"`)
- moeda (`R$`, `real/reais`, `centavos`)
- negativos (`menos vinte`)
- giria (`conto(s)`, `pila(s)`)
- ruido textual/fillers (`eh`, pausas)
- deteccao de ambiguidades com warnings auditaveis

### 2) Extracao numerica separada do NLU

- `app/core.py::extract_slots` agora usa `parse_ptbr_number` antes da decisao final.
- Slots agora carregam metadados numericos:
  - `amount_confidence`
  - `amount_candidates`
  - `amount_warnings`
  - `amount_spans`
  - `normalized_text`

### 3) Guardrail de confirmacao para valores criticos

- Intents monetarios criticos bloqueados sob baixa confianca/ambiguidade:
  - `add_expense`, `add_income`, `set_budget`, `plan_expense`, `plan_income`, `add_goal`, `contribute_goal`
- Se houver risco, o comando **nao executa** e retorna pergunta objetiva:
  - valor numerico + por extenso
  - opcao de confirmacao por "sim/nao"
- Fluxo de confirmacao pendente por origem (`source`) com TTL configuravel.

### 4) STT com mais observabilidade e controle

- `app/stt.py` agora registra:
  - texto bruto por segmento
  - confianca media por palavra (quando disponivel)
  - warnings de baixa confianca
- Novo suporte opcional a gramatica Vosk:
  - `VOSK_GRAMMAR_PATH`
  - exemplo pronto: `models/vosk_numeric_grammar.sample.json`
- API de metadados:
  - `transcribe_wav_detailed`
  - `get_last_transcription_meta`

### 5) Logs estruturados ponta a ponta

- Cada comando recebe `correlation_id`.
- Trilha registrada:
  - entrada
  - metadados de audio/STT
  - texto normalizado
  - entidades numericas
  - intent/confidencia
  - guardrail (motivos)
  - decisao final (executado ou confirmacao)
- Campos sao salvos em log de app e no `slots` da tabela `logs`.

### 6) Pos-correcao contextual auditavel

- Ranking de candidatos numericos usa contexto historico (mediana por tipo/categoria):
  - candidatos proximos do historico ganham score
  - outliers perdem score
- **Nao corrige dinheiro automaticamente**: contexto apenas influencia score/confirmacao.

## Arquivos principais alterados

- `app/number_normalizer_ptbr.py` (novo)
- `app/core.py`
- `app/stt.py`
- `app/api.py`
- `app/config.py`
- `tests/test_number_normalizer_ptbr.py` (novo)
- `tests/test_core.py`
- `tools/evaluate_numeric_pipeline.py` (novo)
- `tools/numeric_eval_dataset.json` (novo)
- `docs/numeric_reliability_report.md` (gerado)
- `logs/numeric_eval_report.json` (gerado)

## Como testar

### Testes automatizados

```powershell
python -m pytest -q
```

### Harness de avaliacao numerica (antes vs depois)

```powershell
python tools/evaluate_numeric_pipeline.py
```

Saidas:
- `logs/numeric_eval_report.json`
- `docs/numeric_reliability_report.md`

## Evidencia quantitativa (dataset local)

Execucao atual do harness:

- **Accuracy numerica (antes): 33.33%**
- **Accuracy numerica (depois): 95.83%**
- **Taxa de ambiguidade (depois): 20.83%** (casos enviados para confirmacao)
- **Falso positivo sem confirmacao (depois): 0.00%**

## Parametros configuraveis (env vars)

- `ENABLE_NUMERIC_GUARDRAIL` (default: `true`)
- `NUMERIC_PARSE_CONFIDENCE_THRESHOLD` (default: `0.76`)
- `STT_CONFIDENCE_THRESHOLD` (default: `0.62`)
- `CONFIRMATION_TTL_SECONDS` (default: `180`)
- `NUMERIC_MAX_CANDIDATES` (default: `4`)
- `VOSK_GRAMMAR_PATH` (opcional)
- `VOSK_ENABLE_WORD_CONFIDENCE` (default: `true`)

## Recomendacoes STT (quando controlavel)

- usar modelo PT-BR de melhor qualidade;
- habilitar confianca por palavra;
- avaliar VAD para evitar corte de inicio de palavra (ex.: "doze" -> "seis");
- manter audio mono 16k PCM e monitorar ruido/ganho;
- testar gramaticas de dominio para comandos monetarios.
