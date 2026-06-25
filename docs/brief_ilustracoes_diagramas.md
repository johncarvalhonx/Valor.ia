# Brief para ilustrações — Valor.ia

Este documento é um **roteiro técnico** para produzir três figuras do projeto **Valor.ia**: DER do banco, esquema de montagem do ESP32 e diagrama de arquitetura. Todo o conteúdo abaixo foi extraído do repositório (código e documentação) para servir de base direta — basta transpor para o formato visual escolhido (Figma, draw.io, Inkscape, PowerPoint, etc.).

---

## Como usar este brief

1. **Leia a seção “Orientações gerais”** no final (legenda, estilo, o que evitar).
2. Para cada figura, use as **tabelas e listas** como checklist: nada crítico foi omitido de propósito.
3. **Pinagem ESP32:** existe uma diferença entre o guia em `docs/montagem_hardware_esp32_pt-BR.md` + `firmware/esp32_voice_client/README.md` e o arquivo **fonte atual** `firmware/esp32_voice_client/esp32_voice_client.ino`. As duas variantes estão documentadas; alinhe com o time qual versão a figura deve representar (recomenda-se priorizar o **firmware `.ino`** como “implementação atual”, e opcionalmente uma nota de rodapé citando o guia legado).

---

## Figura 1 — Diagrama Entidade-Relacionamento (DER)

### Contexto

- **SGBD:** SQLite 3.
- **Arquivo físico:** `finance.db` (caminho padrão definido em `app/config.py`; tabelas criadas em `app/db.py` via `init_db()`).
- **Chaves estrangeiras:** não há `FOREIGN KEY` declarada no DDL; relações abaixo são **lógicas/de domínio** (mesmo valor de `category` em `transactions`, `budgets` e `plans`).

### Entidades e atributos (copiar para o diagrama)

#### `transactions`

| Atributo   | Tipo (SQLite) | Restrições / notas                          |
|-----------|----------------|---------------------------------------------|
| `id`      | INTEGER        | PK, AUTOINCREMENT                           |
| `kind`    | TEXT           | NOT NULL — valores de uso: `income`, `expense` |
| `amount`  | REAL           | NOT NULL                                    |
| `category`| TEXT           | Nullable; alinhada às categorias do app      |
| `ts`      | TEXT           | NOT NULL — timestamp em ISO UTC             |

**Índices:** `idx_transactions_ts` (`ts`), `idx_transactions_kind` (`kind`), `idx_transactions_category` (`category`).

#### `budgets`

| Atributo         | Tipo    | Restrições                    |
|------------------|---------|-------------------------------|
| `category`       | TEXT    | PK                            |
| `monthly_limit`  | REAL    | NOT NULL                      |

#### `plans`

| Atributo    | Tipo    | Restrições / notas                                      |
|------------|---------|---------------------------------------------------------|
| `id`       | INTEGER | PK, AUTOINCREMENT                                       |
| `name`     | TEXT    | Opcional                                                |
| `kind`     | TEXT    | NOT NULL (ex.: receita/despesa conforme domínio)        |
| `amount`   | REAL    | NOT NULL                                                |
| `category` | TEXT    | Opcional                                                |
| `cadence`  | TEXT    | NOT NULL (periodicidade: texto livre no schema)         |
| `start_ts` | TEXT    | NOT NULL                                                |
| `end_ts`   | TEXT    | Opcional                                                |
| `active`   | INTEGER | NOT NULL, DEFAULT 1 — booleano como 0/1                |

**Índice:** `idx_plans_active` (`active`).

#### `goals`

| Atributo          | Tipo    | Restrições                    |
|-------------------|---------|-------------------------------|
| `id`              | INTEGER | PK, AUTOINCREMENT             |
| `name`            | TEXT    | NOT NULL                      |
| `target_amount`   | REAL    | NOT NULL                      |
| `current_amount`  | REAL    | NOT NULL, DEFAULT 0           |
| `target_date`     | TEXT    | Opcional                      |
| `created_ts`      | TEXT    | NOT NULL                      |

**Índice:** `idx_goals_name` (`name`).

#### `logs`

| Atributo     | Tipo    | Restrições / notas                                        |
|--------------|---------|------------------------------------------------------------|
| `id`         | INTEGER | PK, AUTOINCREMENT                                          |
| `ts`         | TEXT    | NOT NULL                                                   |
| `source`     | TEXT    | Origem do evento (ex.: `ui`, `api`, identificador textual) |
| `raw_text`   | TEXT    | Entrada bruta / texto original                             |
| `transcript` | TEXT    | Transcrição STT, se houver                                 |
| `intent`     | TEXT    | Intenção NLU                                               |
| `slots`      | TEXT    | JSON serializado (parâmetros extraídos)                   |
| `reply`      | TEXT    | Resposta gerada ao usuário                                 |
| `success`    | INTEGER | Booleano 0/1                                               |
| `latency_ms` | REAL   | Latência em ms (opcional)                                  |

**Índice:** `idx_logs_ts` (`ts`).

### Relacionamentos sugeridos no DER (cardinalidade lógica)

Desenhar como **associação por valor** (não FK física):

- **`transactions.category` — `budgets.category`:** N — 1 (várias transações podem usar a mesma categoria que tem um orçamento; transação pode ter categoria sem orçamento).
- **`transactions.category` — `plans.category`:** N — 1 (mesma ideia; plano pode existir sem transações naquele mês).
- **`logs`:** entidade **independente** (auditoria); opcionalmente ligar semanticamente a “sessão/comando” sem FK — no diagrama pode ficar isolada ou com linha tracejada “registra eventos do sistema”.

### Valores de domínio úteis para anotação no diagrama (opcional)

Categorias usadas no código da aplicação (`app/core.py`, lista `CATEGORIES`):  
`food`, `transport`, `health`, `entertainment`, `bills`, `market`, `housing`, `education`, `savings`, `investment`, `debt`, `travel`, `other`, `general`.

---

## Figura 2 — Esquema de pinagem e montagem (ESP32 + periféricos I2S)

### Contexto

Hardware de referência do **cliente de voz**:

- **MCU:** ESP32 (DevKit típico).
- **Microfone I2S:** INMP441 (ou compatível: WS/LRCLK, BCLK/SCK, SD/DATA, VCC, GND).
- **Saída de áudio I2S:** MAX98357A (DIN, BCLK, LRC/LRCLK, VIN, GND, SPK+/SPK−).
- **Botão:** push-to-talk (um terminal ao pino GPIO, outro ao GND; firmware usa pull-up interno).
- **LED de status:** onboard em muitas placas no GPIO2 ou LED externo com resistor (~220–330 Ω).
- **Alimentação:** GND comum entre todos os módulos; microfone em **3,3 V**; MAX98357A frequentemente em **5 V ou 3,3 V** conforme módulo (ver silk/datasheet da placa breakout).

### Duas tabelas de pinagem (escolher qual representar na figura principal)

#### Variante A — Documentação do repositório (`docs/montagem_hardware_esp32_pt-BR.md` e README do firmware)

| Função              | Módulo     | Sinal no módulo | GPIO ESP32 |
|---------------------|------------|-----------------|------------|
| Mic I2S — dados     | INMP441    | SD (DATA)       | **32**     |
| Mic I2S — clock bit | INMP441    | SCK (BCLK)      | **33**     |
| Mic I2S — word sel. | INMP441    | L/R ou WS       | **25**     |
| Mic alimentação     | INMP441    | VCC             | **3V3**    |
| Mic terra           | INMP441    | GND             | **GND**    |
| Spk I2S — dados     | MAX98357A  | DIN             | **22**     |
| Spk I2S — clock bit | MAX98357A  | BCLK            | **26**     |
| Spk I2S — word sel. | MAX98357A  | LRC / LRCLK     | **27**     |
| Spk alimentação     | MAX98357A  | VIN             | **5 V ou 3V3** (módulo) |
| Spk terra           | MAX98357A  | GND             | **GND**    |
| Push-to-talk        | Botão      | —               | **15** → GND |
| LED status          | LED        | —               | **2** (com resistor se externo) |

#### Variante B — Código atual `esp32_voice_client.ino` (constantes no topo do arquivo)

| Função              | Módulo     | Sinal no módulo | GPIO ESP32   |
|---------------------|------------|-----------------|--------------|
| Mic I2S — word sel. | INMP441    | WS / LRCLK      | **19**       |
| Mic I2S — dados     | INMP441    | SD / DATA       | **23**       |
| Mic I2S — clock bit | INMP441    | SCK / BCLK      | **18**       |
| Spk I2S — word sel. | MAX98357A  | WS / LRC        | **26**       |
| Spk I2S — dados     | MAX98357A  | DIN (SD)        | **27**       |
| Spk I2S — clock bit | MAX98357A  | BCLK / SCK      | **14**       |
| Push-to-talk        | Botão      | —               | **4** → GND  |
| LED status          | —          | —               | **2**        |

Alimentação e GND: iguais à Variante A (GND comum; VCC do mic em 3,3 V; VIN do amp conforme módulo).

### O que a figura deve mostrar (checklist de montagem)

1. **Bloco ESP32** com pinos relevantes rotulados (3V3, GND, 5V se usado, GPIOs da tabela escolhida).
2. **Bloco INMP441** com VCC, GND, SD, SCK, WS/LR.
3. **Bloco MAX98357A** com VIN, GND, DIN, BCLK, LRC e saída para **alto-falante 8 Ω** (polaridade SPK+/SPK−).
4. **Botão** esquemático: entre GPIO e GND (indicar pull-up interno no texto da legenda).
5. **LED** no GPIO2 (indicar resistor em série se for LED externo).
6. **Nota de segurança curta:** não aplicar 5 V em pino 3,3 V do ESP32; conferir datasheet do breakout do MAX98357A.

### Fluxo funcional (para setas ou caixa de texto ao lado do esquema)

1. Boot: ESP32 conecta ao Wi-Fi.
2. Checagem: HTTP `GET /api/summary` no servidor Flask (host/porta configurados no firmware).
3. Gravação: ao pressionar o botão, captura áudio I2S (~16 kHz, 16 bits, mono), monta WAV.
4. Envio: `POST /api/audio` com `Content-Type: audio/wav`.
5. Resposta: JSON com texto da resposta e URL opcional para TTS; download do WAV TTS e reprodução pelo I2S de saída.

**Porta padrão do servidor no projeto:** `5005` (exemplo no firmware: `SERVER_PORT = 5005`).

---

## Figura 3 — Arquitetura geral do sistema Valor.ia

### Visão em camadas (elementos para caixas e setas)

| Camada / componente | Descrição curta | Tecnologia / local no repo |
|--------------------|-----------------|----------------------------|
| **Cliente web**    | Interface mobile-first, envia texto e opcionalmente áudio via browser | `app/templates/`, `app/static/` — rotas `GET /` e `GET /mobile` (`app/main.py`) |
| **Cliente físico** | ESP32 captura voz e reproduz resposta | `firmware/esp32_voice_client/` |
| **API HTTP**       | REST sob prefixo `/api` | `app/api.py` (Blueprint), Flask `app/main.py` |
| **Pipeline de voz**| Áudio → WAV → STT → texto | `app/api.py` (`/api/audio`), `app/stt.py` |
| **NLU**            | Classificação de intenção + slots | `app/nlu.py`, modelo em `models/nlu_model.json` (treino: `tools/train_nlu.py`, dataset `nlu_dataset.jsonl`) |
| **Motor financeiro** | Regras de negócio: transações, orçamentos, planos, metas, resumos, simulações | `app/core.py` |
| **Módulos de IA**  | Alertas, dicas, previsão, perfil, enriquecimento de respostas | `app/ai/` (`alerts`, `tips`, `forecast`, `profile`, `chat`, …) |
| **TTS**            | Geração de áudio de resposta (arquivo servido por rota dedicada) | `app/tts.py` — motor configurável (ex.: `edge-tts` quando disponível, fallback local conforme `app/config.py`) |
| **Persistência**   | Banco relacional local | SQLite — `app/db.py`, arquivo `finance.db` |
| **Modelo STT offline** | ASR local opcional | Vosk — diretório `vosk-model-pt/`, variável `VOSK_MODEL_DIR` |
| **Observabilidade** | Log de interações | Tabela `logs` no SQLite |

### Endpoints REST (para rotular na caixa “API” ou em legenda)

Prefixo base: **`/api`**.

| Método | Caminho | Função resumida |
|--------|---------|-----------------|
| POST   | `/api/text`     | Comando em texto → NLU + motor + resposta JSON (+ TTS opcional) |
| POST   | `/api/audio`    | Upload WAV → STT + mesmo pipeline de `/api/text` |
| GET    | `/api/tts/<file_id>` | Servir arquivo WAV gerado para TTS |
| GET    | `/api/summary`  | Resumo financeiro |
| GET    | `/api/planner`  | Planejamento (query `months`) |
| GET    | `/api/tips`     | Dicas |
| GET/POST | `/api/goals`  | Listar/criar metas |
| DELETE | `/api/goals/<id>` | Remover meta |
| GET    | `/api/plans`    | Planos |
| GET    | `/api/logs`     | Logs recentes |
| GET    | `/api/transactions/recent` | Transações recentes |
| GET/POST | `/api/nlu/dataset` | Dataset NLU |
| POST   | `/api/nlu/retrain` | Retreinar modelo NLU |

**Segurança (opcional no diagrama):** requisições à API podem exigir token Bearer (`API_AUTH_TOKEN` / `API_AUTH_REQUIRED` em `app/config.py`).

### Fluxo principal (numerar setas de 1 a 7 na figura)

1. **Entrada:** usuário envia **texto** (`POST /api/text`) ou **áudio** (`POST /api/audio`) — da UI web ou do ESP32.
2. **Normalização de áudio:** se áudio, conversão/validação para WAV compatível; depois **STT** (Vosk se habilitado) produz texto.
3. **NLU:** intenção e slots a partir do texto.
4. **Motor (`core`):** executa ação (CRUD transações, orçamentos, planos, metas, consultas, simulações).
5. **Enriquecimento:** módulos `app/ai/*` podem complementar a resposta (alertas, previsão, perfil, etc.).
6. **Saída:** JSON com resposta textual; se TTS ativo, gera arquivo e inclui URL `GET /api/tts/...`.
7. **Persistência e auditoria:** leitura/gravação em `transactions`, `budgets`, `plans`, `goals`; registro em `logs`.

### Fronteiras externas (para desenhar “nuvem” ou caixa pontilhada)

- **Rede local:** ESP32 e PC na mesma LAN; servidor Flask em IP fixo configurado no firmware.
- **Internet opcional:** se `TTS_ENGINE` usar `edge-tts`, há chamada a serviço Microsoft para síntese; caso contrário pode permanecer local — pode citar na legenda como “opcional conforme configuração”.

## Orientações gerais para o designer

- **DER:** usar notação Chen, UML ou IDEF1X — manter **nomes de tabelas e colunas idênticos** aos do banco para o trabalho acadêmico bater com o código.
- **ESP32:** preferir **um diagrama único** com a variante acordada (A ou B); se o relatório exigir fidelidade ao código, usar **Variante B** e mencionar Variante A apenas em nota.
- **Arquitetura:** diagrama de **componentes** ou **C4 (nível contêiner)** funciona bem; evitar misturar classe de implementação com protocolo na mesma caixa sem rótulo claro.
- **Cores:** sugerir paleta única (ex.: azul = cliente, verde = servidor, cinza = armazenamento, laranja = ML/modelos).
- **Exportação:** PNG/SVG alta resolução; se o trabalho exigir vetor, priorizar SVG/PDF.

---

*Documento gerado a partir do estado do repositório Valor.ia. Referências principais: `app/db.py`, `app/main.py`, `app/api.py`, `docs/montagem_hardware_esp32_pt-BR.md`, `firmware/esp32_voice_client/esp32_voice_client.ino`, `docs/review_workspace.md`, `docs/justificativa_tecnica.md`.*
