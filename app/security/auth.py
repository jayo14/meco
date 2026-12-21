"""
Owner authentication for every API endpoint except sign-in and liveness.

The owner is either a browser with a wallet session cookie, or a script holding API_AUTH_TOKEN.
"""
import logging
import secrets

from fastapi import Header, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.settings import get_settings
from app.security.session import session_wallet

logger = logging.getLogger("meco.security.auth")
security_bearer = HTTPBearer(auto_error=False)

SESSION_COOKIE = "miko_session"
# Cross-site pages cannot set a custom header without passing CORS, which blocks them.
CSRF_HEADER = "X-Miko"
TOKEN_CALLER = "operator-token"


def server_secret() -> str:
    """Fail closed: with no API_AUTH_TOKEN configured, nothing can be read or changed."""
    configured = (get_settings().api_auth_token or "").strip()
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Miko is locked until API_AUTH_TOKEN is set on the server.",
        )
    return configured


def _reject(detail: str, code: int = status.HTTP_401_UNAUTHORIZED) -> HTTPException:
    return HTTPException(status_code=code, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def verify_operator_access(
    request: Request,
    auth_header: HTTPAuthorizationCredentials | None = Security(security_bearer),  # noqa: B008
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> str:
    """Return who is calling: the owner's wallet address, or TOKEN_CALLER."""
    secret = server_secret()
    provided = (auth_header.credentials if auth_header else x_api_key or "").strip()
    if provided:
        if secrets.compare_digest(provided.encode(), secret.encode()):
            return TOKEN_CALLER
        logger.warning("Rejected request with wrong operator token.")
        raise _reject("Wrong operator token.")

    wallet = session_wallet(request.cookies.get(SESSION_COOKIE, ""), secret)
    if wallet is None:
        raise _reject("Sign in first.")
    if request.method not in ("GET", "HEAD", "OPTIONS") and CSRF_HEADER not in request.headers:
        raise _reject("Missing request header.", status.HTTP_403_FORBIDDEN)
    return wallet
