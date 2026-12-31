import jwt
from app.core.logger import logger
from fastapi import Request
from app.core.config import settings
from app.features.auth.authenticated_user import User
from uuid import UUID

# Get JWT token from request (cookie or header)
def get_jwt(request: Request) -> str:
    """
    Tries to extract JWT token from cookie named 'AccessToken'.
    If not found, tries from Authorization header.
    """
    
    # Try to get JWT from cookies
    access_token = request.cookies.get("AccessToken")
    if access_token:
        return access_token
    
    # Try to get JWT from Authorization header
    authorization_header: str = request.headers.get("Authorization")

    if authorization_header and authorization_header.startswith("Bearer "):
        access_token = authorization_header.split(" ")[1].strip()
        if access_token:
            return access_token
        else:
            return "Error: No JWT found in Authorization header."
    else:
        return "Error: Authorization header missing"

def voice_worker_audience() -> str:
    """The audience of the voice worker credential, accepted only by the worker's endpoints."""

    return f"https://{settings.APP_BASE_URL.strip()}/voice-worker"


def tenant_purge_audience() -> str:
    """The audience of the internal tenant purge credential."""

    return f"https://{settings.APP_BASE_URL.strip()}/tenant-purge"


def get_tenant_purge_tenant_id(token: str) -> UUID:
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=["HS512"],
        audience=tenant_purge_audience(),
        issuer=f"https://{settings.APP_BASE_URL.strip()}",
    )
    tenant_id = payload.get("tntid")
    if not tenant_id:
        raise jwt.InvalidTokenError("Tenant purge token is missing tntid")
    return UUID(tenant_id)


# Get user info from JWT token
def get_user_from_jwt(token: str, *, allow_voice_worker: bool = False) -> User:
    audiences = [f"https://{settings.APP_BASE_URL}"]
    if allow_voice_worker:
        audiences.append(voice_worker_audience())
    try:
        # Get the decoded JWT payload
        payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=["HS512"],
                audience=audiences,
                issuer=f"https://{settings.APP_BASE_URL}"
            )
        
        # Return a User object constructed from the JWT claims
        return User(
            user_id=UUID(payload.get("uid")),
            username=payload.get("uname"),
            email=payload.get("email") or payload.get("uname"),
            roles=payload.get("http://schemas.microsoft.com/ws/2008/06/identity/claims/role", []),
            tenant_id=UUID(payload.get("tntid"))
        )
    except jwt.ExpiredSignatureError:
        raise

    except jwt.InvalidTokenError as e:
        raise