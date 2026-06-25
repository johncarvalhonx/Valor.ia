# internal_libs.http

Minimal HTTP helpers for this workspace.

## Implemented subset

- `CORS(app, resources=..., **options)` compatible with the usage in `app/main.py`.

## Notes

- Adds CORS headers via `after_request`.
- Supports wildcard resource paths (example: `/api/*`).
- Designed to keep current API behavior without depending on `flask-cors`.

