 # Uso de jumpers macho‑fêmea na montagem

> Arquivo curto: explica o que e um jumper macho-femea e como usa-lo nas conexoes do projeto Valor.ia (ESP32 + INMP441 + MAX98357A + botao + LED).

 ---

 ## O que é um jumper macho‑fêmea

 - Jumper macho‑fêmea (M‑F) é um cabo com um conector macho numa extremidade e um conector fêmea na outra.
 - A extremidade **macho** tem um pino metálico exposto. A extremidade **fêmea** tem um encaixe que recebe um pino macho.

 ## Quando usar no projeto

 - Use M‑F quando precisar ligar um pino macho de um módulo (ex.: INMP441, MAX98357A) à entrada de uma protoboard ou ao header do ESP32.
 - É o tipo mais comum neste projeto porque muitos módulos têm pinos masculinos expostos e o ESP32/ protoboard esperam pinos macho.

 ## Como identificar as extremidades

 - Ponta macho: pino metálico rígido (insira em furos/protoboard).
 - Ponta fêmea: encaixe com orifício (encaixa sobre pinos macho de módulos).

 ## Regra prática simples

 - Ponta **fêmea** → encaixe no **pino macho** do módulo.
 - Ponta **macho** → insira no **furo da protoboard** ou no **header fêmea** do ESP32.

 ## Passo a passo prático para cada ligação (exemplos do projeto)

 1. Verifique o pino do módulo:
    - Se o pino do módulo for **macho** (pino metálico), use a extremidade **fêmea** do jumper nele.
 2. Insira a extremidade **macho** do jumper na protoboard ou no header do ESP32 correspondente.
 3. Para sinais de alimentação, siga cores:
    - Vermelho = VCC (3.3V)
    - Preto = GND
    - Amarelo/Branco = sinais (DATA, CLK)

 Exemplos práticos:
 - INMP441 `VCC` (pino macho) ← jumper F → M → `ESP32 3V3` (pino/header/protoboard)
 - INMP441 `SD` ← jumper F → M → linha da protoboard conectada ao `GPIO32` do ESP32
 - MAX98357A `DIN` ← jumper F → M → `GPIO22` do ESP32
 - Botão: se o botão estiver na protoboard, pode usar ponta **macho** na linha da protoboard; se o botão tiver pinos macho expostos, use ponta **fêmea** nele.

 ## Dicas e cuidados

 - Use cabos curtos para reduzir ruído e falsos contatos.
 - Confirme sempre GND comum entre todos os módulos.
 - Verifique tensões antes de conectar (não aplique 5V no pino 3.3V do microfone/ESP32).
 - Aperte levemente a conexão fêmea no pino macho do módulo para evitar falso contato.
 - Mantenha um padrão de cores para facilitar depuração.

 ---

 Arquivo: `docs/jumper_macho_femea_pt-BR.md`

