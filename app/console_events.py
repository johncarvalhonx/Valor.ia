"""Console profissional do backend Valor.ia.

Bus de eventos categorizados (SISTEMA, ARDUINO, SITE, USUÁRIO, CHAT,
MICROFONE, IA, BANCO DE DADOS, ERRO) renderizados com a biblioteca
``rich``: badges coloridos, ícones, payloads em árvore, banner com
painel de status, contadores em tempo real e snapshot periódico.

A API pública (``emit``, ``add_listener``, ``install_logging_bridge``,
``render_banner``, ``Category``, ``ALL_CATEGORIES``) é preservada para
manter compatibilidade com o restante do projeto.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from typing import Any, Callable, Optional

from rich import box
from rich.align import Align
from rich.columns import Columns
from rich.console import Console, Group
from rich.panel import Panel
from rich.rule import Rule
from rich.status import Status
from rich.table import Table
from rich.text import Text


class Category:
    SISTEMA = "SISTEMA"
    ARDUINO = "ARDUINO"
    SITE = "SITE"
    USUARIO = "USUÁRIO"
    CHAT = "CHAT"
    MICROFONE = "MICROFONE"
    IA = "IA"
    BANCO = "BANCO DE DADOS"
    ERRO = "ERRO"


ALL_CATEGORIES = (
    Category.SISTEMA,
    Category.ARDUINO,
    Category.SITE,
    Category.USUARIO,
    Category.CHAT,
    Category.MICROFONE,
    Category.IA,
    Category.BANCO,
    Category.ERRO,
)

# Paleta calibrada para boa leitura sobre fundo escuro — tons levemente
# claros, sem brilho excessivo. Usados tanto para o ícone quanto para o
# nome da categoria (sem background pesado).
_CATEGORY_COLOR = {
    Category.SISTEMA:   "#7aa2f7",  # azul suave
    Category.ARDUINO:   "#7dcfff",  # ciano
    Category.SITE:      "#bb9af7",  # roxo claro
    Category.USUARIO:   "#e0af68",  # âmbar
    Category.CHAT:      "#c0caf5",  # branco-azulado
    Category.MICROFONE: "#f7768e",  # rosa-coral
    Category.IA:        "#9ece6a",  # verde
    Category.BANCO:     "#73daca",  # verde-água
    Category.ERRO:      "#f7768e",  # vermelho-coral
}

_CATEGORY_ICON = {
    Category.SISTEMA:   "⚙",
    Category.ARDUINO:   "🔌",
    Category.SITE:      "🌐",
    Category.USUARIO:   "👤",
    Category.CHAT:      "💬",
    Category.MICROFONE: "🎤",
    Category.IA:        "🤖",
    Category.BANCO:     "🗄",
    Category.ERRO:      "⛔",
}

_ASCII_ICON = {
    Category.SISTEMA:   "[*]",
    Category.ARDUINO:   "[~]",
    Category.SITE:      "[@]",
    Category.USUARIO:   "[U]",
    Category.CHAT:      "[#]",
    Category.MICROFONE: "[M]",
    Category.IA:        "[A]",
    Category.BANCO:     "[D]",
    Category.ERRO:      "[!]",
}

_LEVEL_GLYPH = {
    "info":    ("·", "dim"),
    "ok":      ("✓", "bold green"),
    "warning": ("⚠", "bold yellow"),
    "error":   ("✗", "bold red"),
}

_LEVEL_GLYPH_ASCII = {
    "info":    (".", "dim"),
    "ok":      ("+", "bold green"),
    "warning": ("!", "bold yellow"),
    "error":   ("x", "bold red"),
}

_LEVEL_MSG_STYLE = {
    "info":    "default",
    "ok":      "green",
    "warning": "yellow",
    "error":   "bold red",
}

_BADGE_WIDTH = 16  # alinhamento das categorias mais longas (BANCO DE DADOS, MICROFONE)


def _supports_unicode() -> bool:
    encoding = (getattr(sys.stdout, "encoding", "") or "").lower()
    if "utf" in encoding:
        return True
    if os.name == "nt":
        # Tenta reconfigurar o stdout para utf-8 (Python 3.7+)
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
            return True
        except Exception:
            return False
    return False


_UNICODE_ENABLED: Optional[bool] = None


def _unicode_enabled() -> bool:
    global _UNICODE_ENABLED
    if _UNICODE_ENABLED is None:
        _UNICODE_ENABLED = _supports_unicode()
    return _UNICODE_ENABLED


def _make_console() -> Console:
    no_color = bool(os.environ.get("VALORIA_CONSOLE_NO_COLOR"))
    # Reconfigura stdout para UTF-8 sempre que possível (idempotente).
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    return Console(
        force_terminal=None if no_color else True,
        color_system=None if no_color else "auto",
        highlight=False,
        soft_wrap=False,
        emoji=False,
        markup=True,
        log_time=False,
        log_path=False,
        legacy_windows=False,  # garante ANSI moderno mesmo em conhost
    )


def _set_window_title(title: str) -> None:
    if os.name != "nt":
        try:
            sys.stdout.write(f"\x1b]0;{title}\x07")
            sys.stdout.flush()
        except Exception:
            pass
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except Exception:
        pass


def _format_uptime(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _shorten_middle(text: str, max_len: int) -> str:
    """Trunca uma string preservando início e fim (útil para paths longos)."""
    if len(text) <= max_len:
        return text
    if max_len < 8:
        return text[: max_len - 1] + "…"
    head = max_len // 3
    tail = max_len - head - 1
    return f"{text[:head]}…{text[-tail:]}"


class _Sink:
    """Sink singleton responsável pela renderização e bookkeeping."""

    _instance: Optional["_Sink"] = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        # RLock para permitir reentrância entre clear_event_log → render_banner.
        self._lock = threading.RLock()
        self._console = _make_console()
        self._last_key: Optional[tuple[str, str]] = None
        self._last_emit_ts: float = 0.0
        self._suppressed_count: int = 0
        self._listeners: list[Callable[[dict], None]] = []
        self._counters: Counter = Counter()
        self._level_counters: Counter = Counter()
        self._started_at: float = time.time()
        self._boot_mode: bool = False
        self._boot_status: Optional[Status] = None
        try:
            self._dedup_window = float(os.getenv("VALORIA_CONSOLE_DEDUP_S", "1.5"))
        except (TypeError, ValueError):
            self._dedup_window = 1.5

    @classmethod
    def instance(cls) -> "_Sink":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @property
    def console(self) -> Console:
        return self._console

    @property
    def started_at(self) -> float:
        return self._started_at

    @property
    def counters(self) -> Counter:
        return self._counters

    @property
    def level_counters(self) -> Counter:
        return self._level_counters

    def add_listener(self, fn: Callable[[dict], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def emit(
        self,
        category: str,
        message: str,
        *,
        payload: Any = None,
        level: str = "info",
    ) -> None:
        ts = datetime.now()
        event = {
            "ts": ts,
            "category": category,
            "message": message,
            "payload": payload,
            "level": level,
        }
        with self._lock:
            key = (category, message)
            now = time.time()
            if (
                payload is None
                and key == self._last_key
                and (now - self._last_emit_ts) < self._dedup_window
            ):
                self._suppressed_count += 1
                self._last_emit_ts = now
                return

            if self._suppressed_count:
                self._render_suppressed(self._suppressed_count)
                self._suppressed_count = 0

            self._last_key = key
            self._last_emit_ts = now

            self._counters[category] += 1
            self._level_counters[level] += 1

            if self._boot_mode and level != "error":
                # Durante o boot, apenas atualiza o spinner — não polui a tela.
                if self._boot_status is not None:
                    try:
                        short = message if len(message) <= 60 else message[:57] + "…"
                        self._boot_status.update(
                            f"[bold bright_blue]Inicializando Valor.ia[/] "
                            f"[dim]· {short}[/]"
                        )
                    except Exception:
                        pass
            else:
                self._render_event(event)

            for fn in list(self._listeners):
                try:
                    fn(event)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # renderização
    # ------------------------------------------------------------------
    def _render_suppressed(self, count: int) -> None:
        word = "mensagem" if count == 1 else "mensagens"
        idente = "idêntica" if count == 1 else "idênticas"
        agr = "agrupada" if count == 1 else "agrupadas"
        text = Text(
            f"    ↳ + {count} {word} {idente} {agr}",
            style="dim italic",
        )
        try:
            self._console.print(text)
        except Exception:
            sys.stdout.write(str(text) + "\n")

    def _render_event(self, event: dict) -> None:
        ts: datetime = event["ts"]
        category: str = event["category"]
        message: str = event["message"]
        level: str = event["level"]
        payload: Any = event["payload"]

        use_unicode = _unicode_enabled()

        glyph_map = _LEVEL_GLYPH if use_unicode else _LEVEL_GLYPH_ASCII
        glyph, glyph_style = glyph_map.get(level, glyph_map["info"])
        msg_style = _LEVEL_MSG_STYLE.get(level, "default")

        category_color = _CATEGORY_COLOR.get(category, "white")
        bar = "▎" if use_unicode else "|"

        # Linha:  HH:MM:SS.mmm   ▎ CATEGORIA      glyph  mensagem
        line = Text(no_wrap=True, overflow="ellipsis")
        line.append(ts.strftime("%H:%M:%S"), style="grey50")
        line.append(ts.strftime(".%f")[:4], style="grey30")
        line.append("  ")
        line.append(bar, style=f"bold {category_color}")
        line.append(" ")
        # Nome em bold + cor da categoria, sem background
        cat_label = f"{category:<{_BADGE_WIDTH - 2}}"
        line.append(cat_label, style=f"bold {category_color}")
        line.append(" ")
        line.append(glyph, style=glyph_style)
        line.append(" ")
        line.append(message, style=msg_style)

        try:
            self._console.print(line)
        except Exception:
            sys.stdout.write(line.plain + "\n")
            sys.stdout.flush()

        if payload not in (None, {}, [], ""):
            self._render_payload(payload, category_color)

        # Linha em branco após cada registro para respiração visual.
        try:
            self._console.print()
        except Exception:
            sys.stdout.write("\n")
            sys.stdout.flush()

    def _render_payload(self, payload: Any, category_color: str) -> None:
        """Renderiza um payload (dict, list, string) como árvore identada."""
        # Alinha o connector abaixo da barra vertical ▎ da categoria.
        # Prefixo: 12 (ts) + 2 (spaces) = 14, ▎ em col 14.
        indent = " " * 14
        connector = "├" if _unicode_enabled() else "|"
        last_connector = "└" if _unicode_enabled() else "`"
        vbar_style = category_color

        # Calcula espaço disponível para o valor (evita wrap feio em terminais estreitos).
        try:
            term_width = self._console.size.width
        except Exception:
            term_width = 100
        # 14 (indent) + 1 (connector) + 1 (space) + max_key + 2 (spaces) = ~18 + max_key
        # deixamos 2 colunas de margem de segurança
        max_value_width = max(20, term_width - 14 - 4 - 22 - 2)

        if isinstance(payload, dict) and payload:
            items = list(payload.items())
            max_key = min(max((len(str(k)) for k in payload.keys()), default=0), 22)
            for i, (k, v) in enumerate(items):
                c = last_connector if i == len(items) - 1 else connector
                value_str = _shorten_middle(self._format_value(v), max_value_width)
                key_text = Text(no_wrap=True, overflow="ellipsis")
                key_text.append(indent)
                key_text.append(c, style=vbar_style)
                key_text.append(" ")
                key_text.append(f"{str(k):<{max_key}}", style="bold white")
                key_text.append("  ")
                key_text.append(value_str, style="dim white")
                try:
                    self._console.print(key_text)
                except Exception:
                    sys.stdout.write(key_text.plain + "\n")
        elif isinstance(payload, list) and payload:
            for i, v in enumerate(payload):
                c = last_connector if i == len(payload) - 1 else connector
                value_str = _shorten_middle(self._format_value(v), max_value_width + 22)
                item_text = Text(no_wrap=True, overflow="ellipsis")
                item_text.append(indent)
                item_text.append(c, style=vbar_style)
                item_text.append(" ")
                item_text.append(value_str, style="dim white")
                try:
                    self._console.print(item_text)
                except Exception:
                    sys.stdout.write(item_text.plain + "\n")
        else:
            text = _shorten_middle(self._format_value(payload), max_value_width + 22)
            line = Text(no_wrap=True, overflow="ellipsis")
            line.append(indent)
            line.append(last_connector, style=vbar_style)
            line.append(" ")
            line.append(text, style="dim white")
            try:
                self._console.print(line)
            except Exception:
                sys.stdout.write(line.plain + "\n")

    @staticmethod
    def _format_value(v: Any) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if v is None:
            return "—"
        if isinstance(v, (dict, list)):
            try:
                txt = json.dumps(v, ensure_ascii=False, default=str)
            except Exception:
                txt = str(v)
            return _shorten_middle(txt, 110)
        return _shorten_middle(str(v), 110)


# ----------------------------------------------------------------------
# API pública
# ----------------------------------------------------------------------


def emit(
    category: str,
    message: str,
    *,
    payload: Any = None,
    level: str = "info",
) -> None:
    """Emite um evento no console do operador."""
    if category not in ALL_CATEGORIES:
        category = Category.SISTEMA
    if level not in {"info", "ok", "warning", "error"}:
        level = "info"
    _Sink.instance().emit(category, message, payload=payload, level=level)


def add_listener(fn: Callable[[dict], None]) -> None:
    """Registra um callback que recebe cada evento."""
    _Sink.instance().add_listener(fn)


class ConsoleLogBridge(logging.Handler):
    """Encaminha warnings/errors do stdlib logger para o bus do console."""

    def emit(self, record: logging.LogRecord) -> None:  # type: ignore[override]
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        if record.levelno >= logging.ERROR:
            category = Category.ERRO
            level = "error"
        elif record.levelno >= logging.WARNING:
            category = Category.SISTEMA
            level = "warning"
        else:
            return
        short_name = record.name.replace("voice_finance.", "")
        emit(category, f"[{short_name}] {message}", level=level)


def install_logging_bridge(logger_name: str = "voice_finance") -> None:
    """Conecta warnings/errors do logging Python ao console de eventos.

    Também silencia loggers ruidosos de bibliotecas externas (werkzeug,
    flask) — eles tendem a poluir o console com mensagens de baixo nível.
    """
    target = logging.getLogger(logger_name)
    if not any(isinstance(handler, ConsoleLogBridge) for handler in target.handlers):
        bridge = ConsoleLogBridge(level=logging.WARNING)
        bridge.setLevel(logging.WARNING)
        target.addHandler(bridge)

    # Silencia o access log padrão do werkzeug (POST/GET 200 OK). Os
    # eventos relevantes da API são re-emitidos pelo bus via api.py.
    for noisy in ("werkzeug", "flask.app", "asyncio", "urllib3"):
        lg = logging.getLogger(noisy)
        lg.setLevel(logging.ERROR)
        # Garante que esses logs não vão para o stderr nativo.
        lg.propagate = False
        for h in list(lg.handlers):
            lg.removeHandler(h)


# ----------------------------------------------------------------------
# Banner / status snapshot
# ----------------------------------------------------------------------


_LOGO_BIG = (
    "██╗   ██╗ █████╗ ██╗      ██████╗ ██████╗    ██╗ █████╗ \n"
    "██║   ██║██╔══██╗██║     ██╔═══██╗██╔══██╗   ██║██╔══██╗\n"
    "██║   ██║███████║██║     ██║   ██║██████╔╝   ██║███████║\n"
    "╚██╗ ██╔╝██╔══██║██║     ██║   ██║██╔══██╗   ██║██╔══██║\n"
    " ╚████╔╝ ██║  ██║███████╗╚██████╔╝██║  ██║██╗██║██║  ██║\n"
    "  ╚═══╝  ╚═╝  ╚═╝╚══════╝ ╚═════╝ ╚═╝  ╚═╝╚═╝╚═╝╚═╝  ╚═╝"
)


def _build_logo(console: Console) -> Text:
    """Logo gradiente em ASCII; usa Unicode quando suportado, ASCII como fallback."""
    if _unicode_enabled() and console.size.width >= 70:
        lines = _LOGO_BIG.strip("\n").splitlines()
        colors = ["bright_blue", "blue", "magenta", "magenta", "bright_magenta", "bright_magenta"]
        rendered = Text()
        for i, raw in enumerate(lines):
            color = colors[i % len(colors)]
            rendered.append(raw + "\n", style=f"bold {color}")
        return rendered
    return Text("V A L O R . I A", style="bold bright_blue", justify="center")


def _build_header_panel(
    *,
    console: Console,
    api_host: str,
    api_port: int,
    api_enabled: bool,
    ssl: bool,
) -> Panel:
    scheme = "https" if ssl else "http"
    api_url = f"{scheme}://{api_host}:{api_port}" if api_enabled else "desativada"
    api_status = "[bold green]● ATIVA[/]" if api_enabled else "[bold yellow]● OFFLINE[/]"

    logo = _build_logo(console)

    subtitle = Text("Backend Console · Real-time Monitoring", style="dim italic", justify="center")
    version = Text("v1.0  ·  build 2026.05", style="dim", justify="center")

    info_table = Table.grid(expand=True, padding=(0, 2))
    info_table.add_column(justify="right", style="dim")
    info_table.add_column(justify="left")
    info_table.add_column(justify="right", style="dim")
    info_table.add_column(justify="left")

    now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    info_table.add_row(
        "API",
        f"[bold cyan]{api_url}[/]   {api_status}",
        "Iniciado",
        f"[white]{now}[/]",
    )
    info_table.add_row(
        "Host",
        f"[bold]{platform.node()}[/]",
        "Sistema",
        f"[white]{platform.system()} {platform.release()}[/]",
    )
    info_table.add_row(
        "Python",
        f"[bold]{platform.python_version()}[/]",
        "PID",
        f"[white]{os.getpid()}[/]",
    )

    group = Group(
        Align.center(logo),
        Align.center(subtitle),
        Align.center(version),
        Text(""),
        info_table,
    )

    return Panel(
        group,
        title="[bold white on blue]  VALOR.IA  [/]",
        title_align="left",
        subtitle="[dim]pressione Ctrl+C para sair[/]",
        subtitle_align="right",
        border_style="bright_blue",
        box=box.HEAVY,
        padding=(1, 2),
    )


def _build_categories_legend() -> Panel:
    use_unicode = _unicode_enabled()
    bar = "▎" if use_unicode else "|"
    cells: list[Text] = []
    for cat in ALL_CATEGORIES:
        color = _CATEGORY_COLOR.get(cat, "white")
        t = Text()
        t.append(bar + " ", style=f"bold {color}")
        t.append(cat, style=f"bold {color}")
        cells.append(t)

    # 4 colunas, distribuídas em linhas, com uma linha em branco entre elas.
    cols_per_row = 4
    grid = Table.grid(expand=True, padding=(0, 1))
    for _ in range(cols_per_row):
        grid.add_column(justify="left")

    blank = Text("")
    rows: list[list[Text]] = []
    for i in range(0, len(cells), cols_per_row):
        chunk = cells[i : i + cols_per_row]
        while len(chunk) < cols_per_row:
            chunk.append(blank)
        rows.append(chunk)

    for idx, row in enumerate(rows):
        grid.add_row(*row)
        if idx < len(rows) - 1:
            # Quebra visual entre linhas de categorias.
            grid.add_row(*([blank] * cols_per_row))

    return Panel(
        grid,
        title="[dim]categorias monitoradas[/]",
        title_align="left",
        border_style="grey42",
        box=box.ROUNDED,
        padding=(0, 1),
    )


_LAST_BANNER_PARAMS: Optional[dict] = None


def _hard_clear(console: Console) -> None:
    """Limpa a tela inteira incluindo scrollback via sequências ANSI.

    Usa \x1b[H (home), \x1b[2J (limpa viewport) e \x1b[3J (limpa scrollback).
    Suportado por Windows Terminal moderno, conhost com VT habilitado, e
    todos os terminais Unix-like. Não usa ``os.system`` para evitar
    consumir stdin do processo pai.
    """
    try:
        sys.stdout.write("\x1b[H\x1b[2J\x1b[3J")
        sys.stdout.flush()
    except Exception:
        try:
            console.clear()
        except Exception:
            pass


def render_boot_intro() -> None:
    """Entra em modo boot: limpa a tela e mostra apenas um spinner.

    Durante o boot, eventos normais são silenciados visualmente e usados
    para atualizar a legenda do spinner. Erros ainda são exibidos.
    Para sair do modo boot, chame :func:`render_banner`.
    """
    sink = _Sink.instance()
    console = sink.console
    _set_window_title("Valor.ia · Inicializando…")
    if os.environ.get("VALORIA_CONSOLE_CLEAR", "1") != "0":
        _hard_clear(console)
    console.print()

    with sink._lock:
        sink._boot_mode = True
        if sink._boot_status is None:
            try:
                status = console.status(
                    "[bold bright_blue]Inicializando Valor.ia[/]",
                    spinner="dots",
                    spinner_style="bright_blue",
                )
                status.start()
                sink._boot_status = status
            except Exception:
                sink._boot_status = None


def render_banner(
    *,
    api_host: str,
    api_port: int,
    api_enabled: bool,
    ssl: bool = False,
    clear_screen: Optional[bool] = None,
) -> None:
    """Imprime o cabeçalho do console no início da execução."""
    global _LAST_BANNER_PARAMS
    _LAST_BANNER_PARAMS = {
        "api_host": api_host,
        "api_port": api_port,
        "api_enabled": api_enabled,
        "ssl": ssl,
    }

    sink = _Sink.instance()
    console = sink.console

    _set_window_title("Valor.ia · Backend Console")

    # Sai do modo boot e para o spinner antes de limpar a tela.
    with sink._lock:
        sink._boot_mode = False
        if sink._boot_status is not None:
            try:
                sink._boot_status.stop()
            except Exception:
                pass
            sink._boot_status = None

    if clear_screen is None:
        clear_screen = os.environ.get("VALORIA_CONSOLE_CLEAR", "1") != "0"
    if clear_screen:
        _hard_clear(console)

    console.print()
    console.print(
        _build_header_panel(
            console=console,
            api_host=api_host,
            api_port=api_port,
            api_enabled=api_enabled,
            ssl=ssl,
        )
    )
    console.print(_build_categories_legend())
    console.print()
    console.print(Rule("[bold bright_blue]LIVE EVENT STREAM[/]", style="bright_blue"))
    console.print()


def clear_event_log() -> None:
    """Limpa toda a saída e re-renderiza apenas o banner.

    Os contadores acumulados são preservados; apenas o histórico visual
    do stream é descartado.
    """
    if _LAST_BANNER_PARAMS is None:
        return
    sink = _Sink.instance()
    with sink._lock:  # serializa contra emissões concorrentes
        sink._last_key = None
        sink._suppressed_count = 0
        render_banner(clear_screen=True, **_LAST_BANNER_PARAMS)


def start_clear_watcher() -> threading.Thread:
    """Inicia uma thread daemon que escuta Enter no stdin para limpar o log.

    Retorna a thread para o chamador. A função é idempotente: chamadas
    repetidas retornam a thread já em execução.
    """
    existing = getattr(start_clear_watcher, "_thread", None)
    if existing is not None and existing.is_alive():
        return existing

    def _loop() -> None:
        while True:
            try:
                line = sys.stdin.readline()
            except (KeyboardInterrupt, EOFError):
                return
            except Exception:
                return
            if not line:  # EOF / stdin fechado
                return
            try:
                clear_event_log()
            except Exception:
                pass

    t = threading.Thread(target=_loop, name="valoria-console-clear-watcher", daemon=True)
    t.start()
    start_clear_watcher._thread = t  # type: ignore[attr-defined]
    return t


def render_status_snapshot(*, title: str = "Status snapshot") -> None:
    """Imprime um painel com uptime e contadores acumulados."""
    sink = _Sink.instance()
    console = sink.console
    uptime = time.time() - sink.started_at

    counters = sink.counters
    levels = sink.level_counters
    total = sum(counters.values())

    use_unicode = _unicode_enabled()
    bar = "▎" if use_unicode else "|"

    # Tabela de contadores por categoria
    table = Table.grid(expand=True, padding=(0, 2))
    table.add_column(justify="left")
    table.add_column(justify="left")
    table.add_column(justify="left")

    cells: list[Text] = []
    for cat in ALL_CATEGORIES:
        c = counters.get(cat, 0)
        color = _CATEGORY_COLOR.get(cat, "white")
        t = Text()
        t.append(bar + " ", style=f"bold {color}")
        t.append(f"{cat:<14}", style=f"bold {color}")
        t.append(f"{c:>5}", style="bold white")
        cells.append(t)

    # Distribui em 3 colunas
    rows = (len(cells) + 2) // 3
    for r in range(rows):
        a = cells[r] if r < len(cells) else Text("")
        b = cells[r + rows] if r + rows < len(cells) else Text("")
        c = cells[r + 2 * rows] if r + 2 * rows < len(cells) else Text("")
        table.add_row(a, b, c)

    # Rodapé com totais
    summary = Table.grid(expand=True, padding=(0, 2))
    summary.add_column(justify="left")
    summary.add_column(justify="left")
    summary.add_column(justify="left")
    summary.add_column(justify="left")

    summary.add_row(
        Text.assemble(("Uptime  ", "dim"), (_format_uptime(uptime), "bold cyan")),
        Text.assemble(("Eventos ", "dim"), (f"{total}", "bold white")),
        Text.assemble(("OK ", "dim"), (f"{levels.get('ok', 0)}", "bold green")),
        Text.assemble(
            ("Warn ", "dim"),
            (f"{levels.get('warning', 0)}", "bold yellow"),
            ("    Err ", "dim"),
            (f"{levels.get('error', 0)}", "bold red"),
        ),
    )

    panel = Panel(
        Group(summary, Rule(style="grey30"), table),
        title=f"[bold cyan]{title}[/]",
        title_align="left",
        border_style="cyan",
        box=box.ROUNDED,
        padding=(1, 2),
    )
    console.print()
    console.print(panel)
    console.print()


def render_farewell() -> None:
    """Painel mostrado quando o operador encerra o console (Ctrl+C)."""
    sink = _Sink.instance()
    console = sink.console
    uptime = time.time() - sink.started_at
    total = sum(sink.counters.values())

    msg = Text()
    msg.append("✓ ", style="bold green")
    msg.append("Console encerrado pelo operador.\n\n", style="bold white")
    msg.append(f"Uptime:  ", style="dim")
    msg.append(_format_uptime(uptime), style="bold cyan")
    msg.append(f"     Eventos processados: ", style="dim")
    msg.append(str(total), style="bold white")
    msg.append("\n\nValor.ia · Backend Console", style="dim italic")

    panel = Panel(
        Align.center(msg),
        border_style="bright_blue",
        box=box.HEAVY,
        padding=(1, 4),
    )
    console.print()
    console.print(panel)
    console.print()
