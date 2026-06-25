# ESP32 Cliente de Voz do Valor.ia

Firmware de referencia para transformar o ESP32 (programado na Arduino IDE) no
cliente fisico do Valor.ia. Ele funciona como interface de voz:
captura o audio via microfone I2S, envia o WAV para o backend Python, recebe o
JSON com a intenção/resposta, baixa o TTS e reproduz no alto‑falante.

## Hardware sugerido

| Função                | Componente                        | GPIO padrão (ajuste se preciso) |
|----------------------|-----------------------------------|---------------------------------|
| Microfone I2S        | INMP441                           | BCLK=33, WS=25, SD=32           |
| Amplificador I2S     | MAX98357A                         | BCLK=26, LRCLK=27, DIN=22       |
| Botão push‑to‑talk   | Push button com pull‑up interno   | GPIO15                          |
| LED de status        | LED on-board (ou LED externo)     | GPIO2                           |

- Todos os GND devem estar em comum.
- O amplificador recebe 5 V, o ESP32 recebe 5 V via USB (ou 3,3 V regulados).

## Fluxo implementado

1. **Boot / Wi‑Fi** – conecta à rede, consulta `/api/summary` para validar o
   backend e deixa o LED aceso indicando “pronto”.
2. **Gravação** – ao pressionar o botão, o LED passa a piscar rápido; o ESP32
   captura ~3 s de áudio mono 16 kHz/16 bits via I2S e armazena em RAM.
3. **Empacotamento** – termina a captura, gera um arquivo WAV válido
   (cabeçalho + dados PCM) respeitando o formato aceito pela rota `/api/audio`.
4. **Envio / processamento** – envia `POST /api/audio` com `Content-Type:
   audio/wav`. O servidor responde com o JSON contendo `ok`, `intent`, `reply`
   e `tts`.
5. **Reprodução** – se `ok`, o firmware faz `GET` na URL do TTS recebida,
   baixa o WAV gerado pelo Python e toca via MAX98357A/I2S. Os estados do LED
   mudam para “processando” e “reproduzindo”.
6. **Erro** – qualquer falha (Wi‑Fi, JSON inválido, TTS indisponível) coloca o
   LED em pisca rápido; após ~1,5 s o dispositivo volta ao estado “pronto”.

## Arquivo principal

- `esp32_voice_client.ino`: sketch completo com:
  - estados `READY`, `RECORDING`, `SENDING`, `PLAYING`, `ERROR`;
  - configuração Wi‑Fi e verificação do backend;
  - inicialização dual I2S (microfone e alto‑falante);
  - captura de PCM, montagem de WAV, envio HTTP, parsing do JSON (`ArduinoJson`);
  - download do WAV de resposta e reprodução via `i2s_write`.

## Como usar

1. Abra o diretório na Arduino IDE ou PlatformIO.
2. Edite as constantes no topo do `.ino`:
   - `WIFI_SSID` / `WIFI_PASS` – rede local.
   - `SERVER_HOST` / `SERVER_PORT` – IP/porta do Flask.
3. Ajuste os GPIOs caso seu hardware use outra pinagem.
4. Instale as bibliotecas (já inclusas no core ESP32): `WiFi`, `HTTPClient`,
   `ArduinoJson` (6.x) e habilite o suporte a ESP32 na IDE.
5. Faça upload para a board. Com o backend rodando (`python -m app.main`), o
   LED ficará aceso indicando que o dispositivo está pronto para ouvir.

## Observações

- O buffer padrão grava 3 segundos (~96 kB), suficiente para comandos curtos.
- O código usa `std::vector`; garanta que a flag `-std=gnu++17` esteja ativa
  (Arduino ESP32 já compila em C++17).
- Para melhorar UX, ajuste `RECORDING_SECONDS`, padrões de LED, ou implemente
  reconexões avançadas (MQTT, OTA, etc.) conforme o TCC exigir.


