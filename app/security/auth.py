"""
Operator authentication for every endpoint that changes state or spends money.
"""
import logging
import secrets

from fastapi import Header, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.settings import get_settings

logger = logging.getLogger("meco.security.auth")
security_bearer = HTTPBearer(auto_error=False)


def verify_operator_access(
    auth_header: HTTPAuthorizationCredentials | None = Security(security_bearer),  # noqa: B008
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> None:
    """Fail closed: with no API_AUTH_TOKEN configured, operator actions are disabled."""
    configured = (get_settings().api_auth_token or "").strip()
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Operator actions are disabled until API_AUTH_TOKEN is set on the server.",
        )

    provided = (auth_header.credentials if auth_header else x_api_key or "").strip()
    if not secrets.compare_digest(provided.encode(), configured.encode()):
        logger.warning("Rejected operator request with missing or wrong credentials.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing operator credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
