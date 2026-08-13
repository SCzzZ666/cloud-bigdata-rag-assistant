import uuid

from starlette.middleware.base import BaseHTTPMiddleware

from app.core.settings import settings


def _new_trace_id() -> str:
    return uuid.uuid4().hex[:16]


class TraceIDMiddleware(BaseHTTPMiddleware):
    """Assign a per-request trace id and echo it back via ``X-Trace-ID``.

    The id is intentionally kept out of the response body so the existing
    ``{success, data, message, error_code}`` envelope contract stays stable.
    """

    def __init__(self, app) -> None:
        super().__init__(app)

    async def dispatch(self, request, call_next):
        if not settings.enable_trace_id:
            return await call_next(request)

        request_id = request.headers.get(settings.trace_id_header) or _new_trace_id()
        response = await call_next(request)
        response.headers[settings.trace_id_header] = request_id
        return response