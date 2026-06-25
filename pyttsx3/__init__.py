"""Compatibility shim backed by local internal_libs.tts implementation."""

from internal_libs.tts import Engine, Voice, init

__all__ = ["Engine", "Voice", "init"]

