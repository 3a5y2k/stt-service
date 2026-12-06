"""Optional bearer authentication for every public API route except health."""

import hmac
import os


def configured_token():
    return os.getenv('STT_API_TOKEN', '').strip()


def authorized(value):
    token = configured_token()
    if not token:
        return True
    prefix = 'Bearer '
    return bool(value and value.startswith(prefix) and
                hmac.compare_digest(value[len(prefix):], token))


def install(app):
    from fastapi.responses import JSONResponse

    @app.middleware('http')
    async def require_api_token(request, call_next):
        if request.url.path == '/health' or authorized(request.headers.get('authorization')):
            return await call_next(request)
        return JSONResponse({'detail': 'API-Token fehlt oder ist ungültig'}, status_code=401,
                            headers={'WWW-Authenticate': 'Bearer'})
