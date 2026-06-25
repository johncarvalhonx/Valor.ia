# internal_libs.audio

Minimal in-repo replacement for the subset of `pydub` used by this project.

## Implemented subset

- `AudioSegment.from_file(...)`
- `AudioSegment.set_channels(...)`
- `AudioSegment.set_frame_rate(...)`
- `AudioSegment.set_sample_width(...)` (16-bit only)
- `AudioSegment.apply_gain(...)`
- `AudioSegment.export(..., format="wav")`
- `AudioSegment.dBFS`
- `CouldntDecodeError`

## Notes

- Focused on the app pipeline (`/api/audio`) and silence check.
- WAV handling is pure stdlib.
- Non-WAV formats use `ffmpeg` CLI when available, same runtime expectation used by pydub.

