# internal_libs.tts

Local text-to-speech implementation with API compatibility for the subset of
`pyttsx3` used by this workspace.

## Implemented subset

- `init()`
- `Engine.getProperty(...)`
- `Engine.setProperty(...)`
- `Engine.save_to_file(...)`
- `Engine.runAndWait()`
- `Voice` metadata entries returned from `getProperty("voices")`

## Notes

- On Windows, synthesis uses `System.Speech` via PowerShell (offline).
- On POSIX, synthesis tries local commands (`espeak` or `say` + `afconvert`).
- If no backend is available, a clear runtime error is raised.
- This module is intentionally small and only covers current project usage.
