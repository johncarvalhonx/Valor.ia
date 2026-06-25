 # Montagem do Hardware ESP32 (Passo a Passo para Iniciantes)

_Este guia explica, em linguagem simples e pratica, como montar o hardware do projeto Valor.ia usando um ESP32, microfone I2S (INMP441), amplificador I2S (MAX98357A), botao push-to-talk e um alto-falante._

 > Observação: siga as recomendações de segurança, verifique voltagens e o datasheet dos seus módulos antes de ligar o circuito.

 ---

 ## 1. Peças e ferramentas necessárias

 - Peças:
   - ESP32 DevKit (ex.: ESP32-DevKitC / NodeMCU ESP32)
   - Módulo microfone I2S INMP441 (ou similar)
   - Módulo amplificador I2S MAX98357A (ou similar)
   - Alto‑falante (8Ω recomendado)
   - Botão push‑to‑talk (momentary push button)
   - LED (3mm ou 5mm) e resistor 220–330 Ω (se usar LED externo)
   - Cabos jumper macho‑fêmea
   - Protoboard (opcional, recomendado para testes)

 - Ferramentas:
   - Computador com Arduino IDE ou PlatformIO (VS Code)
   - Cabo USB para ESP32
   - Multímetro (recomendado)
   - Alicate/decapador de fios (se necessário)

 - Importante:
   - Tenha atenção às voltagens: o ESP32 usa 3.3V. O microfone INMP441 requer 3.3V. O MAX98357A pode aceitar 3.3V ou 5V dependendo da placa — verifique o seu módulo.

 ---

 ## 2. Mapeamento de pinos (padrão do firmware deste projeto)

 - Microfone INMP441 (I2S IN):
   - `VCC` → `3V3` do ESP32
   - `GND` → `GND`
   - `SD` (DATA) → `GPIO32` (I2S_MIC_SD)
   - `SCK` (BCLK) → `GPIO33` (I2S_MIC_SCK)
   - `L/R` ou `WS` (LRCLK) → `GPIO25` (I2S_MIC_WS)

 - Amplificador MAX98357A (I2S OUT):
   - `VIN` → `5V` ou `3V3` (veja o módulo)
   - `GND` → `GND`
   - `DIN` → `GPIO22` (I2S_SPK_SD / DATA)
   - `BCLK` → `GPIO26` (I2S_SPK_SCK)
   - `LRC`/`LRCLK` → `GPIO27` (I2S_SPK_WS)
   - `SPK+` / `SPK-` → alto‑falante (respeitar polaridade)

 - Botão push‑to‑talk:
   - Um lado do botão → `GPIO15` (o firmware usa `INPUT_PULLUP`)
   - Outro lado → `GND`
   - Com `INPUT_PULLUP`, o pino ficará em `HIGH` em repouso e `LOW` ao pressionar.

 - LED de status (opcional):
   - `GPIO2` é usado como LED_PIN (muitas placas já têm LED ligado a esse pino)
   - LED externo: anodo → resistor (220Ω) → `GPIO2`; catodo → `GND`.

 ---

 ## 3. Montagem passo-a-passo (iniciante)

 ### Passo 1 — Organize tudo na bancada

 - Trabalhe em superfície não condutiva e limpa.
 - Separe as peças e ferramentas listadas no item 1.

 ### Passo 2 — Posicione o ESP32 na protoboard

 - Insira o ESP32 na protoboard com as pernas de ambos os lados apoiadas (se usar protoboard).
 - Conecte o cabo USB ao ESP32 apenas depois de verificar ligações.

 ### Passo 3 — Conecte o microfone INMP441

 1. Localize no módulo as marcações `VCC`, `GND`, `SD`, `SCK`, `L/R` (ou `WS`).
 2. Faça as ligações:
    - `VCC` → `ESP32 3V3`
    - `GND` → `ESP32 GND`
    - `SD` → `ESP32 GPIO32`
    - `SCK` → `ESP32 GPIO33`
    - `L/R` (ou `WS`) → `ESP32 GPIO25`
 3. Antes de prosseguir, verifique com o multímetro (modo tensão) que `VCC` do microfone apresenta cerca de 3.3V.

 ### Passo 4 — Conecte o amplificador MAX98357A e o alto‑falante

 1. Identifique os pinos `VIN`, `GND`, `DIN`, `BCLK`, `LRC` no módulo.
 2. Faça as ligações conforme o mapeamento:
    - `VIN` → `5V` ou `3V3` (veja o módulo; para maior volume geralmente usa-se `5V` se o módulo suportar)
    - `GND` → `ESP32 GND`
    - `DIN` → `ESP32 GPIO22`
    - `BCLK` → `ESP32 GPIO26`
    - `LRC` → `ESP32 GPIO27`
    - `SPK+`/`SPK-` → terminal do alto‑falante
 3. Verifique a polaridade do alto‑falante: normalmente `SPK+` é o positivo.
 4. Se usar `VIN = 5V`, ligue o 5V da mesma fonte USB (ou da entrada 5V do ESP32 se presente). Não jogue 5V direto no pino `3V3` do ESP32.

 ### Passo 5 — Conecte o botão push‑to‑talk

 - Um lado do botão → `GPIO15`
 - Outro lado do botão → `GND`
 - Teste pressionando o botão: com a placa ligada, verifique no monitor serial se o firmware detecta a pressão (depois de fazer upload do firmware).

 ### Passo 6 — Conecte o LED (se usar externo)

 - Anodo (perna longa) → resistor 220Ω → `GPIO2`
 - Catodo (perna curta) → `GND`
 - Se preferir usar o LED já integrado na placa, pule este passo.

 ### Passo 7 — Confirme conexões e alimente a placa

 - Verifique visualmente todas as conexões.
 - Confirme GND comum entre ESP32, mic e amp.
 - Conecte o cabo USB ao computador (ou fonte) e observe se há aquecimento anormal.

 ---

 ## 4. Configurar e subir o firmware

 ### 4.1 Ajuste das constantes de rede e servidor

 - Abra `firmware/esp32_voice_client/esp32_voice_client.ino` e edite no topo:
 ```cpp
 constexpr char WIFI_SSID[] = "SEU_SSID";
 constexpr char WIFI_PASS[] = "SUA_SENHA";
 constexpr char SERVER_HOST[] = "192.168.x.y"; // IP do PC que roda o Flask
 constexpr uint16_t SERVER_PORT = 5005; // porta do servidor (padrão 5005)
 ```
 - Salve o arquivo.

 ### 4.2 Upload com Arduino IDE (passos resumidos)

 1. Abra o Arduino IDE.
 2. Instale suporte ESP32 (Board Manager → buscar `esp32` → instalar `esp32 by Espressif Systems`).
 3. Em `Tools` → `Board` escolha `ESP32 Dev Module` ou a placa correspondente.
 4. Selecione a porta COM (Tools → Port).
 5. Abra `esp32_voice_client.ino` e clique em `Upload`.

 - Alternativa: usar PlatformIO no VS Code (recomendado para quem já usa VS Code).

 ---

 ## 5. Preparar e rodar o backend no PC (PowerShell)

 - No Windows (PowerShell), do diretório do projeto:
 ```powershell
 python -m venv .venv
 .venv\\Scripts\\Activate
 pip install --upgrade pip
 pip install -r requirements.txt
 # (Opcional) ativar Vosk, se quiser STT offline
 $env:USE_VOSK='1'
 $env:VOSK_MODEL_DIR='C:\\caminho\\para\\planejador-financas\\vosk-model-pt'
 # Iniciar o aplicativo (console + API)
 python -m app.main
 ```
 - Se o Firewall do Windows perguntar, permita o Python na rede privada para que o ESP32 consiga se conectar.

 ---

 ## 6. Testes e uso (fluxo esperado)

 1. Abra o Monitor Serial (115200 bps) para ver logs do ESP32.
 2. Suba o backend (`python -m app.main`) e confirme que o console mostra `API server on http://0.0.0.0:5005` (ou host/porta configurados).
 3. No ESP32, aguarde a mensagem `Wi‑Fi conectado` e `Servidor disponível` no serial.
 4. Pressione o botão push‑to‑talk, fale por alguns segundos e solte (ou siga o comportamento do firmware).
 5. Fluxo esperado:
    - ESP32 grava via I2S (INMP441) → gera WAV mono 16‑bit → envia `POST /api/audio` ao PC;
    - Backend faz STT (Vosk se configurado) → NLU → executa comando → gera TTS (WAV);
    - ESP32 baixa o `GET /api/tts/<file_id>` e reproduz através do MAX98357A no alto‑falante;
    - Console do backend registra o log e atualiza o dashboard.

 ---

 ## 7. Problemas comuns e como resolver

 - **ESP32 não conecta ao Wi‑Fi**
   - Verifique `WIFI_SSID` e `WIFI_PASS` (case‑sensitive).
   - Certifique‑se de que ESP32 e PC estão na mesma rede/sub‑rede.
   - Reinicie o roteador se necessário.
 -
 - **Servidor inacessível do ESP32**
   - Cheque o IP em `SERVER_HOST` (use o IP local do PC).
   - Verifique Firewall do Windows (libere a porta 5005 temporariamente).
 -
 - **Microfone não grava / STT vazio**
   - Verifique cabos SD/SCK/WS e se o INMP441 está em 3.3V.
   - Confirme que o firmware inicializa I2S e que o ESP32 reconhece bytes (veja logs).
   - Garanta que o backend espera WAV mono 16‑bit 16kHz (o firmware deveria enviar nesse formato).
 -
 - **Sem som na reprodução**
   - Confirme ligação do alto‑falante ao MAX98357A e VIN correto.
   - Teste o alto‑falante com outra fonte para validar funcionamento.
 -
 - **Vosk não carrega**
   - Verifique `VOSK_MODEL_DIR` aponta para a pasta com `am/`, `conf/`, `graph/`.
   - Instale o pacote Python: `pip install vosk`.

 ---

 ## 8. Checklist rápido (antes da demo)

 - [ ] `finance.db` preparado (opcional: `python tools/seed_demo_data.py`).
 - [ ] `WIFI_SSID` / `WIFI_PASS` configurados no firmware.
 - [ ] `SERVER_HOST` apontando para o IP do PC.
 - [ ] Backend rodando: `python -m app.main`.
 - [ ] ESP32 conectado ao Wi‑Fi e servidor OK (ver monitor serial).
 - [ ] Teste de push‑to‑talk realizado e resposta audível.

 ---

 ## 9. Próximos passos / recursos úteis

 - Se preferir, posso gerar um diagrama simples de ligações (imagem SVG/PNG) para imprimir.
 - Se quiser usar PlatformIO, posso criar um `platformio.ini` de exemplo para este firmware.
 - Para melhorar reconhecimento, treine o NLU com logs reais: `python tools/train_nlu.py`.

 ---

 _Arquivo gerado: `docs/montagem_hardware_esp32_pt-BR.md`_


