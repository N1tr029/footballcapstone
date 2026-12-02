"""Keep the installed desktop's private loopback API private to its own UI."""
import os
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


class DesktopGuard(BaseHTTPMiddleware):
    async def dispatch(self,request,call_next):
        if os.environ.get('HINDSIGHT_DESKTOP')=='1':
            host=request.url.hostname
            if host not in ('127.0.0.1','localhost','::1'):
                return JSONResponse({'detail':'Desktop service only accepts localhost requests.'},status_code=403)
            origin=request.headers.get('origin')
            port=request.url.port or 80
            allowed={f'http://127.0.0.1:{port}',f'http://localhost:{port}',f'http://[::1]:{port}'}
            if origin and origin not in allowed:
                return JSONResponse({'detail':'Open this service from the Hindsight desktop app or its local review desk.'},status_code=403)
        return await call_next(request)
