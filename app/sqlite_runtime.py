import ctypes
import os
import sys

from .config import BASE_DIR


def _candidate_dll_paths() -> list[str]:
    env_path = os.getenv("SQLITE_DLL_PATH", "").strip()
    paths = []
    if env_path:
        paths.append(env_path)
    paths.append(os.path.join(BASE_DIR, "sql", "sqlite3.dll"))
    return paths


def prepare_sqlite_runtime() -> str | None:
    """
    Preload a custom sqlite3.dll on Windows if provided.
    Returns the loaded DLL path or None when default runtime is used.
    """
    if sys.platform != "win32":
        return None

    for dll_path in _candidate_dll_paths():
        if not dll_path or not os.path.isfile(dll_path):
            continue
        try:
            dll_dir = os.path.dirname(dll_path)
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(dll_dir)
            ctypes.WinDLL(dll_path)
            return dll_path
        except OSError:
            continue
    return None
