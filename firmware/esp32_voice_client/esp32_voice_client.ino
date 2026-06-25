#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include "driver/i2s.h"
#include "esp_heap_caps.h"

// Forward declaration: garante que funções que usam CommandResult
// possam ser declaradas/compiladas mesmo que a struct seja definida
// mais adiante no arquivo (ou em implementações diferentes).
struct CommandResult;

// -----------------------------
// ## Ajuste as credenciais aqui
// -----------------------------
constexpr char WIFI_SSID[] = "Taguchi902";
constexpr char WIFI_PASS[] = "ryoteruot1";

constexpr char SERVER_HOST[] = "192.168.15.2";   // IP do PC que roda o Flask
constexpr uint16_t SERVER_PORT = 5005;
constexpr char API_AUDIO_PATH[] = "/api/audio";
constexpr char API_HEALTH_PATH[] = "/api/summary";

// -----------------------------
// ## Pinos de hardware
// -----------------------------
constexpr gpio_num_t LED_PIN = GPIO_NUM_2;        // LED integrado (ajuste se usar outro)
constexpr gpio_num_t BUTTON_PIN = GPIO_NUM_15;    // Botão push-to-talk (com pull-up interno)

// I2S IN - Microfone INMP441
constexpr i2s_port_t I2S_MIC_PORT = I2S_NUM_0;
constexpr gpio_num_t I2S_MIC_WS = GPIO_NUM_19;    // L/R CLK
constexpr gpio_num_t I2S_MIC_SD = GPIO_NUM_23;    // DATA
constexpr gpio_num_t I2S_MIC_SCK = GPIO_NUM_18;   // BCLK

// I2S OUT - Amplificador MAX98357A
constexpr i2s_port_t I2S_SPK_PORT = I2S_NUM_1;
constexpr gpio_num_t I2S_SPK_WS = GPIO_NUM_26;
constexpr gpio_num_t I2S_SPK_SD = GPIO_NUM_27;
constexpr gpio_num_t I2S_SPK_SCK = GPIO_NUM_14;

// -----------------------------
// ## Parâmetros de áudio
// -----------------------------
constexpr uint32_t INPUT_SAMPLE_RATE = 8000;      // 8 kHz (Vosk minimo; abaixo disso qualidade cai)
constexpr uint32_t OUTPUT_SAMPLE_RATE = 16000;    // taxa de referencia do I2S de saida
constexpr uint8_t  BITS_PER_SAMPLE = 16;
// Com streaming de upload nao ha buffer de gravacao na RAM:
// o tempo de gravacao pode ser aumentado livremente.
constexpr uint16_t RECORDING_SECONDS = 5;

// -----------------------------
// ## Estados do dispositivo
// -----------------------------
enum class DeviceState : uint8_t {
  READY,
  RECORDING,
  SENDING,
  PLAYING,
  ERROR_STATE
};

DeviceState currentState = DeviceState::READY;
unsigned long lastBlink = 0;
bool ledLevel = false;
bool wifiHealthy = false;
bool serverHealthy = false;
unsigned long lastServerCheck = 0;
constexpr unsigned long SERVER_CHECK_INTERVAL_MS = 30000;

// Timeouts de HTTP — declarados aqui pois sao usados em checkServer()
// (WiFiClient.setTimeout usa SEGUNDOS; HTTPClient.setTimeout usa MILISSEGUNDOS)
constexpr uint32_t HTTP_POST_TIMEOUT_S = 20;    // 20 s para gravar + processar
constexpr uint16_t HTTP_GET_TIMEOUT_MS = 8000;  // 8 s para health check e TTS

// -----------------------------
// ## Utilidades
// -----------------------------
String buildUrl(const char* path) {
  String url = "http://";
  url += SERVER_HOST;
  url += ":";
  url += SERVER_PORT;
  url += path;
  return url;
}

void setState(DeviceState state) {
  currentState = state;
  switch (state) {
    case DeviceState::READY:
      digitalWrite(LED_PIN, (wifiHealthy && serverHealthy) ? HIGH : LOW);
      break;
    case DeviceState::RECORDING:
    case DeviceState::SENDING:
      // piscar devagar para indicar ação
      break;
    case DeviceState::PLAYING:
      digitalWrite(LED_PIN, LOW);
      break;
    case DeviceState::ERROR_STATE:
      // piscada rápida será controlada no loop
      break;
  }
}

void blinkLedPattern(DeviceState state) {
  unsigned long now = millis();
  unsigned long interval = 1000;

  if (state == DeviceState::READY) {
    if (wifiHealthy && serverHealthy) {
      return;
    }
    interval = wifiHealthy ? 500 : 200;
  } else if (state == DeviceState::RECORDING) {
    interval = 150;
  } else if (state == DeviceState::SENDING) {
    interval = 300;
  } else if (state == DeviceState::ERROR_STATE) {
    interval = 80;
  } else {
    return;
  }

  if (now - lastBlink >= interval) {
    lastBlink = now;
    ledLevel = !ledLevel;
    digitalWrite(LED_PIN, ledLevel ? HIGH : LOW);
  }
}

bool isButtonPressed() {
  static bool lastState = true;
  static unsigned long lastDebounce = 0;
  constexpr unsigned long debounceMs = 40;

  bool reading = digitalRead(BUTTON_PIN);
  if (reading != lastState) {
    lastDebounce = millis();
    lastState = reading;
  }

  if ((millis() - lastDebounce) > debounceMs && reading == LOW) {
    return true;
  }
  return false;
}

// -----------------------------
// ## Wi-Fi e saúde do servidor
// -----------------------------
bool connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.printf("[WIFI] Conectando a '%s'", WIFI_SSID);
  uint8_t attempts = 0;
  unsigned long waitMs = 500;
  while (WiFi.status() != WL_CONNECTED && attempts < 10) {
    Serial.print(".");
    delay(waitMs);
    attempts++;
    if (waitMs < 8000) {
      waitMs *= 2;
    }
  }
  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("\n[WIFI] ERRO: Falha apos %u tentativas.\n", attempts);
    return false;
  }
  Serial.println();
  Serial.printf("[WIFI] Conectado! IP: %s | RSSI: %d dBm | Canal: %d\n",
                WiFi.localIP().toString().c_str(), WiFi.RSSI(), WiFi.channel());
  return true;
}

bool checkServer(uint8_t retries = 2) {
  const String url = buildUrl(API_HEALTH_PATH);
  Serial.printf("[SERVER] Health check -> %s\n", url.c_str());
  for (uint8_t attempt = 0; attempt <= retries; ++attempt) {
    HTTPClient http;
    if (!http.begin(url)) {
      Serial.printf("[SERVER] Falha ao abrir HTTP (tentativa %u/%u)\n", attempt + 1, retries + 1);
      http.end();
      delay(200);
      continue;
    }
    http.setTimeout(HTTP_GET_TIMEOUT_MS);
    int code = http.GET();
    http.end();
    if (code > 0 && code < 400) {
      Serial.printf("[SERVER] Servidor OK (HTTP %d)\n", code);
      return true;
    }
    Serial.printf("[SERVER] Falhou (tentativa %u/%u): HTTP %d\n", attempt + 1, retries + 1, code);
    delay(200 * (attempt + 1));
  }
  Serial.println("[SERVER] ERRO: Servidor nao respondeu apos todas as tentativas.");
  return false;
}

// -----------------------------
// ## Configuração do I2S
// -----------------------------
bool initI2SInput() {
  i2s_config_t config = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = INPUT_SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,  // INMP441 entrega 24 bits alinhados à esquerda em 32 bits
    .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,
    .communication_format = I2S_COMM_FORMAT_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 6,
    .dma_buf_len = 256,
    // Use APLL to provide a stable MCLK when required by the I2S peripheral
    // (helps avoid "mclk configure failed" errors on some boards/pin mappings).
    .use_apll = true,
    .tx_desc_auto_clear = false,
    .fixed_mclk = 0
  };

  // Keep the designator order consistent with i2s_pin_config_t (mck, bck, ws, data_out, data_in)
  i2s_pin_config_t pin_config = {
    .mck_io_num = I2S_PIN_NO_CHANGE,
    .bck_io_num = I2S_MIC_SCK,
    .ws_io_num = I2S_MIC_WS,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = I2S_MIC_SD,
  };

  esp_err_t err = i2s_driver_install(I2S_MIC_PORT, &config, 0, nullptr);
  if (err != ESP_OK) {
    Serial.printf("Falha ao iniciar I2S input: %d\n", err);
    return false;
  }
  err = i2s_set_pin(I2S_MIC_PORT, &pin_config);
  if (err != ESP_OK) {
    Serial.printf("Falha ao setar pinos I2S input: %d\n", err);
    return false;
  }
  i2s_set_clk(I2S_MIC_PORT, INPUT_SAMPLE_RATE, I2S_BITS_PER_SAMPLE_32BIT, I2S_CHANNEL_MONO);
  i2s_zero_dma_buffer(I2S_MIC_PORT);
  Serial.printf("[MIC] INMP441 OK | %u Hz | BCLK:GPIO%d WS:GPIO%d DATA:GPIO%d\n",
                INPUT_SAMPLE_RATE, (int)I2S_MIC_SCK, (int)I2S_MIC_WS, (int)I2S_MIC_SD);
  return true;
}

bool initI2SOutput() {
  i2s_config_t config = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
    .sample_rate = OUTPUT_SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
    // ALL_RIGHT duplica o sinal mono nos dois canais do frame I2S (L e R).
    // Isso garante audio independente do pino SD do MAX98357A estar
    // configurado para canal esquerdo ou direito (varia entre breakouts).
    .channel_format = I2S_CHANNEL_FMT_ALL_RIGHT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = 256,
    // Use APLL for a stable MCLK if required by the I2S output peripheral.
    .use_apll = true,
    .tx_desc_auto_clear = true,
    .fixed_mclk = 0
  };

  // Keep the designator order consistent with i2s_pin_config_t (mck, bck, ws, data_out, data_in)
  i2s_pin_config_t pin_config = {
    .mck_io_num = I2S_PIN_NO_CHANGE,
    .bck_io_num = I2S_SPK_SCK,
    .ws_io_num = I2S_SPK_WS,
    .data_out_num = I2S_SPK_SD,
    .data_in_num = I2S_PIN_NO_CHANGE,
  };

  esp_err_t err = i2s_driver_install(I2S_SPK_PORT, &config, 0, nullptr);
  if (err != ESP_OK) {
    Serial.printf("Falha ao iniciar I2S output: %d\n", err);
    return false;
  }
  err = i2s_set_pin(I2S_SPK_PORT, &pin_config);
  if (err != ESP_OK) {
    Serial.printf("Falha ao setar pinos I2S output: %d\n", err);
    return false;
  }
  i2s_zero_dma_buffer(I2S_SPK_PORT);
  Serial.printf("[AMP] MAX98357A OK | %u Hz | BCLK:GPIO%d WS:GPIO%d DATA:GPIO%d\n",
                OUTPUT_SAMPLE_RATE, (int)I2S_SPK_SCK, (int)I2S_SPK_WS, (int)I2S_SPK_SD);
  return true;
}

// -----------------------------
// ## Comunicacao com o backend (streaming)
// -----------------------------
struct CommandResult {
  bool ok = false;
  String intent;
  String reply;
  String heard;
  String ttsUrl;
};

// Preenche os 44 bytes do header WAV padrao (PCM, mono, little-endian).
static void _fillWavHeader(uint8_t* h, uint32_t sampleRate,
                            uint16_t bitsPerSample, uint16_t channels,
                            uint32_t pcmBytes) {
  auto w32 = [](uint8_t* p, uint32_t v) {
    p[0]=v&0xFF; p[1]=(v>>8)&0xFF; p[2]=(v>>16)&0xFF; p[3]=(v>>24)&0xFF;
  };
  auto w16 = [](uint8_t* p, uint16_t v) {
    p[0]=v&0xFF; p[1]=(v>>8)&0xFF;
  };
  uint32_t byteRate   = sampleRate * channels * bitsPerSample / 8;
  uint16_t blockAlign = channels * bitsPerSample / 8;
  memcpy(h,    "RIFF", 4); w32(h+4,  36+pcmBytes);
  memcpy(h+8,  "WAVE", 4); memcpy(h+12, "fmt ", 4);
  w32(h+16, 16); w16(h+20, 1);  w16(h+22, channels);
  w32(h+24, sampleRate); w32(h+28, byteRate);
  w16(h+32, blockAlign); w16(h+34, bitsPerSample);
  memcpy(h+36, "data", 4); w32(h+40, pcmBytes);
}

// Grava audio e envia para o servidor simultaneamente via TCP raw.
// Uso de RAM: dois buffers estaticos de 1 KB total — sem buffer de gravacao.
// O tempo de gravacao (RECORDING_SECONDS) nao tem mais impacto na RAM.
bool streamRecordAndPost(CommandResult& result) {
  const uint32_t pcmBytes   = (uint32_t)INPUT_SAMPLE_RATE * RECORDING_SECONDS * sizeof(int16_t);
  const uint32_t totalBytes = 44 + pcmBytes;

  Serial.printf("[STREAM] Conectando a %s:%u\n", SERVER_HOST, SERVER_PORT);
  Serial.printf("[STREAM] %u s | %u Hz | payload total: %u bytes\n",
                RECORDING_SECONDS, INPUT_SAMPLE_RATE, totalBytes);

  WiFiClient client;
  client.setTimeout(HTTP_POST_TIMEOUT_S);  // em segundos para WiFiClient

  if (!client.connect(SERVER_HOST, SERVER_PORT)) {
    Serial.println("[STREAM] ERRO: Falha na conexao TCP");
    serverHealthy = false;
    return false;
  }
  Serial.println("[STREAM] TCP conectado. Enviando request...");

  // HTTP/1.0 evita chunked-encoding na resposta (mais simples de parsear)
  client.printf("POST %s HTTP/1.0\r\n", API_AUDIO_PATH);
  client.printf("Host: %s:%u\r\n", SERVER_HOST, SERVER_PORT);
  client.print("Content-Type: audio/wav\r\n");
  client.print("X-Client: esp32\r\n");  // forca TTS local (.wav) no backend
  client.printf("Content-Length: %u\r\n", totalBytes);
  client.print("Connection: close\r\n\r\n");

  // Envia header WAV antes de comecar a gravar
  uint8_t wavHeader[44];
  _fillWavHeader(wavHeader, INPUT_SAMPLE_RATE, BITS_PER_SAMPLE, 1, pcmBytes);
  client.write(wavHeader, sizeof(wavHeader));
  Serial.println("[STREAM] Header WAV enviado. Gravando e transmitindo...");

  // Grava e transmite em chunks de 256 amostras (1 KB I2S / 512 B PCM)
  static int32_t rawBuf[256];  // amostras brutas do INMP441 (int32)
  static int16_t pcmBuf[256];  // convertidas para int16 antes de enviar

  size_t totalPcmSent = 0;

  // O I2S entrega amostras na taxa do hardware (8 kHz), o que ja garante o
  // tempo de gravacao correto. Nao usamos deadline por tempo: se usado, um
  // atraso minimo no TCP faz o loop encerrar antes de enviar todos os bytes,
  // e o Flask recebe um body incompleto (Content-Length > bytes recebidos)
  // e nunca envia resposta — causando timeout na leitura abaixo.
  while (totalPcmSent < pcmBytes) {
    if (!client.connected()) {
      Serial.println("[STREAM] ERRO: Conexao perdida durante gravacao");
      serverHealthy = false;
      return false;
    }
    size_t bytesRead = 0;
    esp_err_t err = i2s_read(I2S_MIC_PORT, rawBuf, sizeof(rawBuf),
                             &bytesRead, pdMS_TO_TICKS(500));
    if (err != ESP_OK || bytesRead == 0) continue;

    size_t samplesRead   = bytesRead / sizeof(int32_t);
    size_t pcmAvail      = samplesRead * sizeof(int16_t);
    size_t pcmRemaining  = pcmBytes - totalPcmSent;
    size_t pcmToSend     = (pcmAvail < pcmRemaining) ? pcmAvail : pcmRemaining;
    size_t samplesToSend = pcmToSend / sizeof(int16_t);

    for (size_t i = 0; i < samplesToSend; i++) {
      pcmBuf[i] = (int16_t)(rawBuf[i] >> 12);  // INMP441: 24 bits em frame de 32
    }
    size_t sent = client.write((uint8_t*)pcmBuf, pcmToSend);
    totalPcmSent += sent;
  }
  Serial.printf("[STREAM] Gravacao concluida: %u/%u bytes enviados\n",
                (unsigned)totalPcmSent, (unsigned)pcmBytes);

  // -- Aguarda dados ativamente (ate 60 s) antes de tentar ler --
  // WiFiClient::timedRead() aborta imediatamente quando connected()==false,
  // mesmo que o buffer TCP ainda tenha bytes — por isso nao usamos
  // readStringUntil diretamente apos o servidor fechar a conexao HTTP/1.0.
  Serial.println("[STREAM] Aguardando resposta do servidor (STT+NLU+TTS)...");
  {
    unsigned long deadline = millis() + 60000UL;
    while (millis() < deadline) {
      if (client.available()) break;       // dados prontos para ler
      if (!client.connected()) {
        delay(100);                        // da tempo ao buffer TCP preencher apos FIN
        break;
      }
      delay(5);
    }
  }
  if (!client.available()) {
    Serial.println("[HTTP] ERRO: Sem dados (timeout ou conexao encerrada sem resposta)");
    client.stop();
    serverHealthy = false;
    return false;
  }

  // Le linha de status caractere a caractere (nao depende de timedRead)
  auto readLine = [&](unsigned long timeoutMs) -> String {
    String line;
    unsigned long end = millis() + timeoutMs;
    while (millis() < end) {
      if (client.available()) {
        char c = (char)client.read();
        if (c == '\n') break;
        if (c != '\r') line += c;
        end = millis() + timeoutMs;  // reset no ultimo byte
      } else if (!client.connected()) break;
      else delay(1);
    }
    return line;
  };

  String statusLine = readLine(5000);
  Serial.printf("[HTTP] %s\n", statusLine.c_str());

  int httpCode = 0;
  if (statusLine.startsWith("HTTP/")) {
    int sp = statusLine.indexOf(' ');
    if (sp >= 0) httpCode = statusLine.substring(sp + 1, sp + 4).toInt();
  }

  // Pula headers HTTP ate linha em branco
  while (client.connected() || client.available()) {
    String line = readLine(2000);
    if (line.isEmpty()) break;
  }

  if (httpCode <= 0 || httpCode >= 400) {
    Serial.printf("[HTTP] ERRO: codigo %d\n", httpCode);
    client.stop();
    serverHealthy = false;
    return false;
  }

  // Le corpo JSON — acumula ate a conexao fechar ou 5 s de inatividade
  String jsonBody;
  {
    unsigned long bodyTimeout = millis() + 5000UL;
    while ((client.connected() || client.available()) && millis() < bodyTimeout) {
      if (client.available()) {
        jsonBody += (char)client.read();
        bodyTimeout = millis() + 2000UL;  // renova timer a cada byte recebido
      } else delay(1);
    }
  }
  client.stop();
  Serial.printf("[HTTP] Resposta: HTTP %d | %u bytes\n", httpCode, (unsigned)jsonBody.length());

  DynamicJsonDocument doc(2048);
  auto jerr = deserializeJson(doc, jsonBody);
  if (jerr) {
    Serial.printf("[JSON] ERRO ao parsear: %s\n", jerr.c_str());
    return false;
  }

  result.ok     = doc["ok"]     | false;
  result.intent = String(doc["intent"] | "");
  result.reply  = String(doc["reply"]  | "");
  result.heard  = String(doc["heard"]  | "");
  result.ttsUrl = String(doc["tts"]    | "");

  Serial.printf("[ASR] Transcricao : \"%s\"\n", result.heard.c_str());
  Serial.printf("[NLU] Intent      : \"%s\"\n", result.intent.c_str());
  Serial.printf("[TTS] URL         : %s\n",
                result.ttsUrl.isEmpty() ? "(sem audio)" : result.ttsUrl.c_str());

  if (result.ok) {
    Serial.printf("[SERVER] Resposta: \"%s\"\n", result.reply.c_str());
    serverHealthy = true;
    lastServerCheck = millis();
  } else {
    Serial.printf("[SERVER] Falhou: %s\n", result.reply.c_str());
    serverHealthy = false;
  }
  return result.ok;
}

// Faz streaming do WAV TTS diretamente do servidor para o I2S,
// sem alocar buffer intermediario grande.
// Pico de RAM interna usada: apenas 512 bytes (chunk estatico).
// Antes desta abordagem: std::vector de 100-500 KB na heap interna.
bool streamAndPlayWav(const String& url) {
  HTTPClient http;
  Serial.printf("[HTTP] GET (stream) %s\n", url.c_str());
  if (!http.begin(url)) {
    Serial.println("[HTTP] ERRO: Falha ao abrir conexao para TTS");
    serverHealthy = false;
    return false;
  }
  http.setTimeout(HTTP_GET_TIMEOUT_MS);
  int code = http.GET();
  if (code <= 0 || code >= 400) {
    Serial.printf("[HTTP] ERRO no GET TTS: HTTP %d\n", code);
    http.end();
    serverHealthy = false;
    return false;
  }
  Serial.printf("[HTTP] TTS stream: HTTP %d | Tamanho: %d bytes\n", code, http.getSize());

  WiFiClient* stream = http.getStreamPtr();

  // -- Parseia header WAV via scanner de chunks RIFF --
  // Robusto contra fmt estendido (18/40 bytes) e chunks extras (fact, LIST…)
  // que o pyttsx3/SAPI5 do Windows insere entre fmt e data.
  auto readExact = [&](uint8_t* dst, size_t n) -> bool {
    unsigned long dl = millis() + 5000;
    size_t got = 0;
    while (got < n && millis() < dl) {
      if (stream->available()) { int b = stream->read(); if (b < 0) return false; dst[got++] = (uint8_t)b; }
      else delay(1);
    }
    return got == n;
  };
  auto skipN = [&](uint32_t n) -> bool {
    uint8_t tmp[64];
    while (n > 0) { size_t r = n < 64 ? (size_t)n : 64; if (!readExact(tmp, r)) return false; n -= r; }
    return true;
  };

  // Cabecalho RIFF/WAVE (12 bytes fixos)
  uint8_t riff[12];
  if (!readExact(riff, 12) ||
      memcmp(riff, "RIFF", 4) != 0 || memcmp(riff + 8, "WAVE", 4) != 0) {
    Serial.println("[AMP] ERRO: Nao e um WAV valido (RIFF/WAVE)");
    http.end(); return false;
  }

  uint16_t wavChannels   = 1;
  uint32_t wavSampleRate = OUTPUT_SAMPLE_RATE;
  uint16_t wavBits       = 16;
  uint32_t dataSize      = 0;
  bool fmtFound = false;

  // Escaneia chunks ate encontrar "data"
  while (true) {
    uint8_t hdr[8];
    if (!readExact(hdr, 8)) {
      Serial.println("[AMP] ERRO: Fim inesperado ao ler chunk WAV");
      http.end(); return false;
    }
    uint32_t sz = (uint32_t)hdr[4] | ((uint32_t)hdr[5]<<8)
                | ((uint32_t)hdr[6]<<16) | ((uint32_t)hdr[7]<<24);

    if (memcmp(hdr, "fmt ", 4) == 0) {
      // Le ate 16 bytes do fmt; pula o restante se for fmt estendido (18/40 bytes)
      uint8_t fmt[16] = {};
      uint32_t toRead = sz < 16 ? sz : 16;
      if (!readExact(fmt, toRead)) { http.end(); return false; }
      wavChannels   = (uint16_t)fmt[2]  | ((uint16_t)fmt[3]  << 8);
      wavSampleRate = (uint32_t)fmt[4]  | ((uint32_t)fmt[5]  << 8)
                    | ((uint32_t)fmt[6] << 16) | ((uint32_t)fmt[7] << 24);
      wavBits       = (uint16_t)fmt[14] | ((uint16_t)fmt[15] << 8);
      fmtFound = true;
      uint32_t rem = (sz - toRead) + (sz & 1);  // bytes restantes + pad RIFF se sz impar
      if (rem > 0 && !skipN(rem)) { http.end(); return false; }

    } else if (memcmp(hdr, "data", 4) == 0) {
      dataSize = sz;
      break;  // dados PCM comecam imediatamente apos este ponto

    } else {
      // Chunk desconhecido (fact, LIST, etc.): pula com byte de padding se sz impar
      Serial.printf("[AMP] Pulando chunk desconhecido: %.4s (%u bytes)\n", hdr, sz);
      if (!skipN(sz + (sz & 1))) { http.end(); return false; }
    }
  }

  if (!fmtFound || wavSampleRate == 0 || wavBits == 0 || wavChannels == 0) {
    Serial.println("[AMP] ERRO: Parametros WAV invalidos ou chunk fmt ausente");
    http.end(); return false;
  }

  Serial.printf("[AMP] WAV: %u Hz | %u canal(is) | %u bits | PCM: %u bytes\n",
                wavSampleRate, wavChannels, wavBits, dataSize);

  // Ajusta clock I2S para a taxa do arquivo TTS.
  // CRITICO: usar STEREO mesmo com WAV mono, porque ALL_RIGHT (channel_format
  // do driver) faz framing stereo no fio I2S — duplicando a amostra mono
  // nos slots L e R. Se usarmos MONO aqui, o BCLK fica pela metade
  // (22050*16*1 = 352800 Hz em vez dos 22050*16*2 = 705600 Hz que o
  // MAX98357A espera) e o amp nao reconhece o sinal.
  bool clockChanged = (wavSampleRate != OUTPUT_SAMPLE_RATE);
  if (clockChanged) {
    Serial.printf("[AMP] Ajustando I2S: %u Hz (framing stereo p/ ALL_RIGHT)\n",
                  wavSampleRate);
    i2s_set_clk(I2S_SPK_PORT, wavSampleRate, I2S_BITS_PER_SAMPLE_16BIT,
                I2S_CHANNEL_STEREO);
  }

  if (dataSize > 0 && wavSampleRate > 0 && wavChannels > 0 && wavBits > 0) {
    float durSec = (float)dataSize / (wavSampleRate * wavChannels * (wavBits / 8));
    Serial.printf("[AMP] Duracao estimada: %.1f s\n", durSec);
  }

  // -- Stream PCM -> I2S em chunks de 512 bytes (buffer estatico: zero heap) --
  i2s_zero_dma_buffer(I2S_SPK_PORT);  // limpa residuos antes de comecar
  Serial.println("[AMP] Iniciando escrita no I2S...");
  static uint8_t chunk[512];
  size_t totalPlayed = 0;
  bool ok = true;
  unsigned long lastActivity = millis();
  constexpr unsigned long IDLE_TIMEOUT_MS = 3000;

  while (http.connected() || stream->available()) {
    int avail = stream->available();
    if (avail <= 0) {
      if (millis() - lastActivity > IDLE_TIMEOUT_MS) {
        Serial.println("[AMP] Timeout de idle no stream");
        break;
      }
      delay(1);
      continue;
    }
    lastActivity = millis();
    size_t toRead = ((size_t)avail < sizeof(chunk)) ? (size_t)avail : sizeof(chunk);
    size_t got = stream->readBytes(reinterpret_cast<char*>(chunk), toRead);
    if (got == 0) break;

    size_t written = 0;
    esp_err_t err = i2s_write(I2S_SPK_PORT, chunk, got, &written, portMAX_DELAY);
    if (err != ESP_OK) {
      Serial.printf("[AMP] ERRO I2S durante stream: %d\n", (int)err);
      ok = false;
      break;
    }
    totalPlayed += written;
  }

  http.end();
  Serial.printf("[AMP] Bytes enviados ao DMA: %u (aguardando playback...)\n",
                (unsigned)totalPlayed);

  // i2s_write so bloqueia ate a fila DMA aceitar os bytes — nao ate o audio
  // realmente sair pelo fio. Esperamos o tempo total estimado de playback
  // mais uma margem para garantir que o ultimo chunk toque inteiro.
  // Sem isso, o i2s_set_clk abaixo corta a reproducao no meio.
  if (totalPlayed > 0 && wavSampleRate > 0 && wavChannels > 0 && wavBits > 0) {
    uint32_t bytesPerSec = wavSampleRate * wavChannels * (wavBits / 8);
    uint32_t playMs = (uint32_t)((uint64_t)totalPlayed * 1000ULL / bytesPerSec) + 200;
    Serial.printf("[AMP] Aguardando DMA drenar: %u ms\n", playMs);
    delay(playMs);
  }

  Serial.printf("[AMP] Stream concluido: %u bytes reproduzidos\n", (unsigned)totalPlayed);

  // Restaura clock I2S para o padrao do dispositivo
  if (clockChanged) {
    i2s_set_clk(I2S_SPK_PORT, OUTPUT_SAMPLE_RATE, I2S_BITS_PER_SAMPLE_16BIT,
                I2S_CHANNEL_STEREO);
    Serial.printf("[AMP] Clock I2S restaurado: %u Hz\n", OUTPUT_SAMPLE_RATE);
  }
  if (ok) {
    serverHealthy = true;
    lastServerCheck = millis();
  }
  return ok && totalPlayed > 0;
}

// -----------------------------
// ## Fluxo principal
// -----------------------------
bool handleVoiceInteraction() {
  Serial.println("\n[CICLO] ======= Iniciando interacao de voz =======");
  setState(DeviceState::RECORDING);
  Serial.printf("[MEM] RAM livre: %u bytes | PSRAM livre: %u bytes\n",
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));

  // Fase 1/2: grava e envia simultaneamente via TCP — zero buffer de gravacao.
  Serial.println("[CICLO] [1/2] Gravando e enviando simultaneamente...");
  CommandResult result;
  if (!streamRecordAndPost(result)) {
    setState(DeviceState::ERROR_STATE);
    return false;
  }

  if (result.ttsUrl.isEmpty()) {
    Serial.println("[CICLO] Sem audio TTS na resposta. Encerrando ciclo.");
    setState(DeviceState::READY);
    return true;
  }

  // Fase 2/2: faz streaming do WAV TTS direto para o I2S — zero buffer intermediario.
  Serial.println("[CICLO] [2/2] Streaming e reproducao do TTS...");
  Serial.printf("[MEM] RAM livre antes do stream TTS: %u bytes | PSRAM: %u bytes\n",
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
  setState(DeviceState::PLAYING);
  String fullUrl = result.ttsUrl;
  if (!fullUrl.startsWith("http")) {
    fullUrl = buildUrl(result.ttsUrl.c_str());
  }

  if (!streamAndPlayWav(fullUrl)) {
    Serial.println("[AMP] ERRO: Falha no streaming do TTS");
    setState(DeviceState::ERROR_STATE);
    return false;
  }

  Serial.printf("[MEM] RAM livre apos ciclo: %u bytes\n",
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
  Serial.println("[CICLO] ======= Interacao concluida =======\n");
  setState(DeviceState::READY);
  return true;
}

// -----------------------------
// ## Setup / Loop
// -----------------------------
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n========================================");
  Serial.println("     Valor.ia  |  ESP32 Voice Client    ");
  Serial.println("========================================");
  Serial.printf("Compilado: %s %s\n", __DATE__, __TIME__);
  Serial.printf("[MEM] RAM livre: %u bytes | PSRAM livre: %u bytes\n",
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
  Serial.println("----------------------------------------");

  pinMode(LED_PIN, OUTPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  Serial.printf("[HW] LED -> GPIO%d | Botao PTT -> GPIO%d (pull-up interno)\n",
                (int)LED_PIN, (int)BUTTON_PIN);
  setState(DeviceState::READY);

  Serial.println("[WIFI] Iniciando conexao...");
  wifiHealthy = connectWiFi();
  if (!wifiHealthy) {
    Serial.println("[WIFI] ERRO: Sem Wi-Fi. Entrando em modo de erro.");
    setState(DeviceState::ERROR_STATE);
  } else {
    Serial.printf("[SERVER] Verificando servidor em %s:%u...\n", SERVER_HOST, SERVER_PORT);
    serverHealthy = checkServer();
    lastServerCheck = millis();
    if (!serverHealthy) {
      Serial.printf("[SERVER] ERRO: Servidor %s:%u nao respondeu.\n", SERVER_HOST, SERVER_PORT);
      setState(DeviceState::ERROR_STATE);
    }
  }

  Serial.println("[I2S] Inicializando microfone (INMP441)...");
  bool micOk = initI2SInput();
  Serial.println("[I2S] Inicializando amplificador (MAX98357A)...");
  bool spkOk = initI2SOutput();
  if (!micOk || !spkOk) {
    Serial.println("[I2S] ERRO: Falha ao inicializar audio.");
    setState(DeviceState::ERROR_STATE);
  }

  Serial.println("----------------------------------------");
  if (currentState != DeviceState::ERROR_STATE) {
    Serial.println("[SISTEMA] Pronto! Pressione o botao para falar.");
  } else {
    Serial.println("[SISTEMA] FALHA na inicializacao. Verifique conexoes e reinicie.");
  }
  Serial.println("========================================\n");
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    if (wifiHealthy) {
      Serial.println("[WIFI] Conexao perdida! Tentando reconectar...");
    }
    wifiHealthy = false;
    setState(DeviceState::ERROR_STATE);
    if (connectWiFi()) {
      wifiHealthy = true;
      Serial.println("[SERVER] Verificando servidor apos reconexao...");
      serverHealthy = checkServer();
      lastServerCheck = millis();
      if (serverHealthy) {
        Serial.println("[SISTEMA] Reconectado. Pronto para uso.");
      }
      setState(DeviceState::READY);
    } else {
      delay(2000);
      return;
    }
  } else {
    wifiHealthy = true;
  }

  if (wifiHealthy && (millis() - lastServerCheck) > SERVER_CHECK_INTERVAL_MS) {
    Serial.printf("[SERVER] Verificacao periodica (a cada %lus)...\n",
                  SERVER_CHECK_INTERVAL_MS / 1000);
    bool wasHealthy = serverHealthy;
    serverHealthy = checkServer();
    lastServerCheck = millis();
    if (!wasHealthy && serverHealthy) {
      Serial.println("[SERVER] Servidor voltou a responder.");
    } else if (wasHealthy && !serverHealthy) {
      Serial.println("[SERVER] ATENCAO: Servidor parou de responder.");
    }
  }

  blinkLedPattern(currentState);

  if (currentState == DeviceState::READY && isButtonPressed()) {
    if (!serverHealthy) {
      Serial.println("[BOTAO] Pressionado, mas servidor indisponivel. Aguardando...");
      delay(1000);
      return;
    }
    Serial.println("[BOTAO] Pressionado! Iniciando captura de voz...");
    if (!handleVoiceInteraction()) {
      Serial.println("[CICLO] Interacao falhou. Retornando ao estado PRONTO.");
      delay(1500);
      setState(DeviceState::READY);
    }
  }

  delay(10);
}
