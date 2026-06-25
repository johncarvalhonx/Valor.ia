import argparse
import atexit
import logging
import multiprocessing
import os
import socket
import ssl
import sys
import time
import urllib.request

# Reconfigura stdout/stderr para UTF-8 cedo, antes de qualquer import que
# crie um Console (rich) — assim ícones e spinner funcionam mesmo se o
# console pai não estiver em UTF-8 (cmd.exe legado, redirecionamento, etc.).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from flask import Flask, jsonify, render_template
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge

from . import config, core, db
from .api import bp as api_bp
from .console_events import (
    Category,
    emit as emit_console_event,
    install_logging_bridge,
    render_banner,
    render_boot_intro,
    render_farewell,
    render_status_snapshot,
    start_clear_watcher,
)

logger = logging.getLogger("voice_finance.console")


def _validate_startup_or_raise():
    report = config.validate_startup_config()
    for warning in report.get("warnings", []):
        logger.warning("Config warning: %s", warning)
    errors = report.get("errors", [])
    if errors:
        for error in errors:
            logger.error("Config error: %s", error)
        raise RuntimeError("Invalid startup configuration.")
    return report


def create_app():
    _validate_startup_or_raise()
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_AUDIO_UPLOAD_BYTES
    cors_origins = (
        "*"
        if "*" in set(config.API_CORS_ALLOWED_ORIGINS)
        else config.API_CORS_ALLOWED_ORIGINS
    )
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": cors_origins,
                "allow_headers": ["Content-Type"],
                "methods": ["GET", "POST", "OPTIONS"],
            }
        },
    )
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True
    db.init_db()
    app.register_blueprint(api_bp)

    def _build_initial_state():
        initial_state = {}
        try:
            initial_state = {
                "summary": core.get_summary(),
                "planner": core.get_planner_summary(),
                "goals": db.get_goals(),
            }
        except Exception:
            logger.exception("Failed to build initial UI hydration payload")
            initial_state = {}
        return initial_state

    def _render_ui(template_name: str):
        return render_template(
            template_name,
            initial_state=_build_initial_state(),
            csrf_token="",
            api_base_url=os.getenv("VALORIA_API_BASE_URL", "").strip(),
        )

    @app.route("/")
    def index_ui():
        return _render_ui("index.html")

    @app.route("/mobile")
    def mobile_ui():
        return _render_ui("index.html")

    @app.errorhandler(RequestEntityTooLarge)
    def handle_request_too_large(_exc):
        return jsonify(
            {
                "ok": False,
                "error": "payload_too_large",
                "details": f"Payload excede o limite de {config.MAX_AUDIO_UPLOAD_BYTES} bytes.",
            }
        ), 413

    return app


class BackendLogConsole:
    """Console somente-leitura que mostra eventos do backend em tempo real.

    Toda a saída visual é produzida pelo bus de eventos
    (`app.console_events`); este loop apenas mantém o processo vivo até o
    operador encerrar com Ctrl+C.
    """

    def __init__(
        self,
        *,
        api_host: str = config.DEFAULT_API_HOST,
        api_port: int = config.DEFAULT_API_PORT,
        api_enabled: bool = True,
        use_ssl: bool = False,
    ) -> None:
        self.api_host = api_host
        self.api_port = api_port
        self.api_enabled = api_enabled
        self.use_ssl = use_ssl

    def run(self, *, skip_banner: bool = False) -> None:
        if not skip_banner:
            render_banner(
                api_host=self.api_host,
                api_port=self.api_port,
                api_enabled=self.api_enabled,
                ssl=self.use_ssl,
            )
        try:
            snapshot_interval = float(os.getenv("VALORIA_CONSOLE_SNAPSHOT_S", "0") or 0)
        except (TypeError, ValueError):
            snapshot_interval = 0.0

        try:
            if snapshot_interval > 0:
                next_snapshot = time.time() + snapshot_interval
                while True:
                    sleep_for = max(0.5, next_snapshot - time.time())
                    time.sleep(min(sleep_for, 30))
                    if time.time() >= next_snapshot:
                        render_status_snapshot(title="Status snapshot · automático")
                        next_snapshot = time.time() + snapshot_interval
            else:
                while True:
                    time.sleep(3600)
        except (KeyboardInterrupt, EOFError):
            render_farewell()


def _run_api_server(host, port, use_ssl=False):
    # No subprocesso da API, silencia logs ruidosos do werkzeug ANTES
    # do app.run() — os eventos importantes são re-emitidos pelo bus.
    install_logging_bridge("voice_finance")
    try:
        from werkzeug.serving import WSGIRequestHandler

        # Desabilita o access log padrão ("POST /api/... HTTP/1.1 200 -").
        WSGIRequestHandler.log_request = lambda *args, **kwargs: None  # type: ignore[assignment]
    except Exception:
        pass
    try:
        # Suprime o banner "* Serving Flask app ..." e o warning de dev server.
        from flask import cli as _flask_cli

        _flask_cli.show_server_banner = lambda *args, **kwargs: None  # type: ignore[assignment]
    except Exception:
        pass
    try:
        import warnings

        warnings.filterwarnings("ignore", module="werkzeug")
    except Exception:
        pass
    app = create_app()
    ssl_ctx = "adhoc" if use_ssl else None
    app.run(host=host, port=port, debug=False, use_reloader=False, ssl_context=ssl_ctx)


def _wait_for_api_server(host, port, timeout=15.0, use_ssl=False):
    connect_host = host
    if host in {"0.0.0.0", "::"}:
        connect_host = "127.0.0.1"
    scheme = "https" if use_ssl else "http"
    url = f"{scheme}://{connect_host}:{port}/api/summary"
    ctx = ssl._create_unverified_context() if use_ssl else None
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if ctx:
                with urllib.request.urlopen(url, timeout=1.5, context=ctx):
                    return True
            else:
                with urllib.request.urlopen(url, timeout=1.5):
                    return True
        except Exception:
            try:
                with socket.create_connection((connect_host, port), timeout=1.0):
                    return True
            except OSError:
                pass
        time.sleep(0.3)
    return False


def _stop_api_process(proc):
    if proc and proc.is_alive():
        emit_console_event(Category.SISTEMA, "Encerrando processo da API...", level="warning")
        proc.terminate()
        proc.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(description="Valor.ia - Console do backend")
    parser.add_argument(
        "--host",
        default=config.DEFAULT_API_HOST,
        help=f"API server host (default: {config.DEFAULT_API_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=config.DEFAULT_API_PORT,
        help=f"API server port (default: {config.DEFAULT_API_PORT})",
    )
    parser.add_argument("--no-api", action="store_true",
                        help="Não inicia o servidor Flask da API")
    parser.add_argument("--ssl", action="store_true",
                        help="Serve API/UI via HTTPS com certificado ad-hoc")
    args = parser.parse_args()

    install_logging_bridge("voice_finance")

    startup = _validate_startup_or_raise()

    # Limpa o terminal e mostra apenas uma linha de inicialização.
    # Os eventos do boot aparecem abaixo dela até o sistema estar pronto.
    render_boot_intro()

    emit_console_event(
        Category.SISTEMA,
        "Configuração inicial carregada",
        payload={
            "db_path": startup["settings"].get("db_path"),
            "tts_dir": startup["settings"].get("tts_output_dir"),
            "use_vosk": startup["settings"].get("use_vosk"),
            "tts_engine": startup["settings"].get("tts_engine"),
            "tts_edge_voice": startup["settings"].get("tts_edge_voice"),
        },
    )

    db.init_db()
    emit_console_event(Category.BANCO, "Banco de dados pronto", level="ok")

    api_enabled = not args.no_api
    api_process = None
    if api_enabled:
        api_process = multiprocessing.Process(
            target=_run_api_server,
            args=(args.host, args.port, args.ssl),
        )
        api_process.daemon = False
        api_process.start()
        if _wait_for_api_server(args.host, args.port, use_ssl=args.ssl):
            scheme = "https" if args.ssl else "http"
            emit_console_event(
                Category.SISTEMA,
                f"Servidor da API pronto em {scheme}://{args.host}:{args.port}",
                level="ok",
            )
        else:
            scheme = "https" if args.ssl else "http"
            emit_console_event(
                Category.ERRO,
                f"Servidor da API não respondeu em {scheme}://{args.host}:{args.port}",
                level="error",
            )
        atexit.register(_stop_api_process, api_process)

    # Sistema 100% carregado: limpa o console e mostra o header definitivo.
    # A partir daqui, novos eventos do runtime aparecem abaixo do banner.
    render_banner(
        api_host=args.host,
        api_port=args.port,
        api_enabled=api_enabled,
        ssl=args.ssl,
        clear_screen=True,
    )
    # Enter no stdin → limpa o console e re-renderiza o header.
    start_clear_watcher()

    console = BackendLogConsole(
        api_host=args.host,
        api_port=args.port,
        api_enabled=api_enabled,
        use_ssl=args.ssl,
    )

    try:
        console.run(skip_banner=True)
    finally:
        if api_enabled:
            _stop_api_process(api_process)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
