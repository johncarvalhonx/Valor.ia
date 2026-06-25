# internal_libs

Local implementations that replace external Python dependencies while keeping
the existing project behavior and public APIs stable.

## Packages

- `internal_libs.audio`: minimal audio segment tooling used by `app/api.py`.
- `internal_libs.http`: lightweight CORS support used by `app/main.py`.
- `internal_libs.tts`: local text-to-speech engine with a `pyttsx3`-compatible API.

Each package implements only the subset needed by this workspace.

