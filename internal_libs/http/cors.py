import re
from typing import Any, Dict, Iterable, Optional

from flask import request


def CORS(app, resources=None, **default_options):
    """
    Lightweight replacement for flask_cors.CORS with the subset used here.
    """
    compiled = _compile_resources(resources, default_options)

    @app.after_request
    def _cors_after_request(response):
        options = _match_options(request.path, compiled)
        if not options:
            return response

        supports_credentials = bool(options.get("supports_credentials"))
        request_origin = request.headers.get("Origin")
        origin = _resolve_origin(
            request_origin,
            options.get("origins", "*"),
            supports_credentials=supports_credentials,
        )
        if origin:
            response.headers["Access-Control-Allow-Origin"] = origin
            if origin != "*":
                _append_vary(response, "Origin")

        allow_methods = options.get("methods")
        if allow_methods is None and request.method == "OPTIONS":
            allow_methods = request.headers.get("Access-Control-Request-Method")
        if allow_methods is None:
            allow_methods = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Methods"] = _stringify_header(allow_methods)

        allow_headers = options.get("allow_headers")
        if allow_headers is None and request.method == "OPTIONS":
            allow_headers = request.headers.get("Access-Control-Request-Headers")
            if allow_headers:
                _append_vary(response, "Access-Control-Request-Headers")
        if allow_headers is None:
            allow_headers = "Content-Type, Authorization"
        response.headers["Access-Control-Allow-Headers"] = _stringify_header(allow_headers)

        expose_headers = options.get("expose_headers")
        if expose_headers:
            response.headers["Access-Control-Expose-Headers"] = _stringify_header(
                expose_headers
            )

        if supports_credentials:
            response.headers["Access-Control-Allow-Credentials"] = "true"

        max_age = options.get("max_age")
        if max_age is not None:
            response.headers["Access-Control-Max-Age"] = str(max_age)

        return response

    return app


def _compile_resources(resources, default_options: Dict[str, Any]):
    if isinstance(resources, dict) and resources:
        compiled = []
        for raw_pattern, resource_options in resources.items():
            options = dict(default_options)
            if isinstance(resource_options, dict):
                options.update(resource_options)
            compiled.append((_compile_pattern(str(raw_pattern)), options))
        return compiled

    return [(_compile_pattern("/*"), dict(default_options))]


def _compile_pattern(pattern: str):
    stripped = pattern.strip()
    if not stripped:
        return re.compile(r"^/.*$")

    if _looks_like_regex(stripped):
        return re.compile(stripped)

    escaped = re.escape(stripped).replace(r"\*", ".*")
    return re.compile(f"^{escaped}$")


def _looks_like_regex(pattern: str) -> bool:
    return pattern.startswith("^") or pattern.endswith("$")


def _match_options(path: str, compiled_resources):
    for regex, options in compiled_resources:
        if regex.search(path):
            return options
    return None


def _resolve_origin(
    request_origin: Optional[str],
    origins,
    supports_credentials: bool = False,
):
    if origins == "*" or origins is None:
        if supports_credentials and request_origin:
            return request_origin
        return "*"
    if isinstance(origins, str):
        return origins
    if isinstance(origins, Iterable):
        allowed = {str(item) for item in origins}
        if request_origin in allowed:
            return request_origin
    return None


def _stringify_header(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, Iterable):
        return ", ".join(str(item) for item in value)
    return str(value)


def _append_vary(response, key: str) -> None:
    current = response.headers.get("Vary")
    if not current:
        response.headers["Vary"] = key
        return

    existing = [item.strip() for item in current.split(",") if item.strip()]
    if key.lower() in {item.lower() for item in existing}:
        return
    existing.append(key)
    response.headers["Vary"] = ", ".join(existing)
