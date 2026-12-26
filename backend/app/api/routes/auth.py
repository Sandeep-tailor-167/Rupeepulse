import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import create_session_token
from app.database.connection import get_db
from app.database.models import User
from app.schemas import AuthOut, FirebaseAuthIn, UserOut

log = logging.getLogger("auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])


_FIREBASE_CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/"
    "securetoken@system.gserviceaccount.com"
)
_firebase_certs_cache: dict = {"certs": None, "fetched_at": 0.0}


def _firebase_certs() -> dict:
    """Fetch (and cache ~1h) Firebase securetoken signing certs."""
    import socket
    import time

    now = time.time()
    if _firebase_certs_cache["certs"] and now - _firebase_certs_cache["fetched_at"] < 3600:
        return _firebase_certs_cache["certs"]
    import httpx

    # Some networks have broken IPv6 — force IPv4 for this call.
    _orig_gai = socket.getaddrinfo

    def _ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
        return _orig_gai(host, port, socket.AF_INET, type, proto, flags)

    socket.getaddrinfo = _ipv4_only
    try:
        r = httpx.get(_FIREBASE_CERTS_URL, timeout=15)
        r.raise_for_status()
        _firebase_certs_cache["certs"] = r.json()
        _firebase_certs_cache["fetched_at"] = now
        return r.json()
    finally:
        socket.getaddrinfo = _orig_gai


def _verify_firebase_token(id_token: str) -> dict:
    """Verify a Firebase ID token (RS256, securetoken.google.com certs)."""
    import jwt
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    from app.core.config import get_settings

    project = get_settings().firebase_project_id
    if not project:
        raise HTTPException(500, "FIREBASE_PROJECT_ID not configured")
    try:
        header = jwt.get_unverified_header(id_token)
        kid = header.get("kid")
        certs = _firebase_certs()
        cert_pem = certs.get(kid)
        if not cert_pem:
            # certs rotated — refresh once and retry
            _firebase_certs_cache["fetched_at"] = 0.0
            cert_pem = _firebase_certs().get(kid)
        if not cert_pem:
            raise ValueError(f"Certificate for key id {kid} not found")
        cert = x509.load_pem_x509_certificate(cert_pem.encode())
        public_key = cert.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return jwt.decode(
            id_token,
            public_key,
            algorithms=["RS256"],
            audience=project,
            issuer=f"https://securetoken.google.com/{project}",
        )
    except HTTPException:
        raise
    except Exception as e:
        log.warning("Firebase token verification failed: %s", e)
        raise HTTPException(401, "Invalid Firebase token")


@router.post("/firebase", response_model=AuthOut)
def firebase_login(body: FirebaseAuthIn, db: Session = Depends(get_db)):
    claims = _verify_firebase_token(body.id_token)
    uid = claims.get("user_id") or claims.get("sub")
    email = claims.get("email")
    if not uid or not email:
        raise HTTPException(401, "Token missing user identity")

    user = db.scalar(select(User).where(User.firebase_uid == uid))
    if not user:
        # also match by email if account exists from another provider
        user = db.scalar(select(User).where(User.email == email))
        if user:
            user.firebase_uid = uid
        else:
            user = User(firebase_uid=uid, email=email)
            db.add(user)
    user.display_name = claims.get("name", user.display_name)
    user.photo_url = claims.get("picture", user.photo_url)
    db.commit()
    db.refresh(user)

    token = create_session_token(user.id, user.email)
    return AuthOut(token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
