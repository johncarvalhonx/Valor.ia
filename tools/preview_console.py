"""Demonstração visual do console de eventos do Valor.ia.

Execute com:

    python -m tools.preview_console

Mostra o banner, um conjunto representativo de eventos por categoria,
um snapshot de status e a tela de despedida.
"""
from __future__ import annotations

import time

from app.console_events import (
    Category,
    emit,
    render_banner,
    render_farewell,
    render_status_snapshot,
)


def main() -> None:
    render_banner(api_host="0.0.0.0", api_port=5005, api_enabled=True, ssl=False)

    emit(
        Category.SISTEMA,
        "Configuração inicial carregada",
        payload={
            "db_path": "finance.db",
            "tts_dir": "tts_output",
            "use_vosk": True,
            "tts_engine": "auto",
            "tts_edge_voice": "pt-BR-FranciscaNeural",
        },
        level="ok",
    )
    emit(Category.BANCO, "Banco de dados pronto", level="ok")
    emit(Category.SISTEMA, "Servidor da API pronto em http://0.0.0.0:5005", level="ok")
    time.sleep(0.05)
    emit(Category.SITE, "Cliente conectou-se à interface web", payload={"ip": "192.168.0.42", "ua": "Chrome/126"})
    emit(Category.USUARIO, "João adicionou despesa de R$ 50,00", payload={"valor": 50.0, "categoria": "alimentação"})
    emit(Category.IA, "Categorização sugerida: alimentação", payload={"confiança": 0.94})
    emit(Category.MICROFONE, "Transcrição: \"qual o meu saldo hoje\"", level="info")
    emit(Category.CHAT, "Resposta gerada (132 caracteres)")
    emit(Category.ARDUINO, "Recebido pacote da placa serial", payload={"port": "COM3", "bytes": 42})
    emit(Category.SISTEMA, "Verificação de integridade ok", level="ok")
    emit(Category.SISTEMA, "Latência acima do esperado (250ms)", level="warning")
    emit(Category.ERRO, "Falha ao acessar serviço TTS", payload={"erro": "ConnectionRefused", "host": "edge-tts"}, level="error")

    # Demonstra agrupamento de mensagens repetidas
    for _ in range(4):
        emit(Category.MICROFONE, "Capturando áudio...", level="info")
    time.sleep(0.2)
    emit(Category.MICROFONE, "Áudio capturado (3.2s)", level="ok")

    render_status_snapshot(title="Status snapshot · demo")
    render_farewell()


if __name__ == "__main__":
    main()
