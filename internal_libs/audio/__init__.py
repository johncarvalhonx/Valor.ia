"""Audio helpers used as a local replacement for pydub."""

from .exceptions import CouldntDecodeError
from .segment import AudioSegment

__all__ = ["AudioSegment", "CouldntDecodeError"]

