"""Auth routes: dev email/password + Google OAuth (hybrid)."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import create_access_token
from app.database.connection import get_db
from app.database.models import User
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_response(user: User) -> TokenOut:
    return TokenOut(access_token=create_access_token(user.id, user.email), user=UserOut.model_validate(user))


@router.post("/register", response_model=TokenOut, status_code=201)
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    try:
        user = auth_service.register_user(db, payload.email, payload.password, payload.display_name)
    except auth_service.AuthError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _token_response(user)


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)):
    try:
        user = auth_service.login_user(db, payload.email, payload.password)
    except auth_service.AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return _token_response(user)


@router.get("/google")
def google_login():
    """Redirect to Google OAuth. Requires GOOGLE_CLIENT_ID/SECRET in .env."""
    settings = get_settings()
    if not settings.google_oauth_configured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google OAuth is not configured on this server",
        )
    import uuid
    from urllib.parse import urlencode

    import jwt as pyjwt
    from datetime import datetime, timedelta, timezone

    state = pyjwt.encode(
        {"purpose": "google_login", "jti": uuid.uuid4().hex,
         "iat": datetime.now(timezone.utc), "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        settings.app_secret_key, algorithm="HS256",
    )
    params = urlencode({
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "prompt": "select_account",
        "state": state,
    })
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@router.get("/google/callback")
def google_callback(code: str, state: str, db: Session = Depends(get_db)):
    """Exchange code, verify Google identity, upsert user, redirect to the
    frontend login page with a RupeePulse JWT in the URL fragment."""
    import httpx
    import jwt as pyjwt

    settings = get_settings()
    if not settings.google_oauth_configured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google OAuth is not configured on this server",
        )
    try:
        pyjwt.decode(state, settings.app_secret_key, algorithms=["HS256"])
    except pyjwt.PyJWTError:
        return RedirectResponse("/login.html?auth_error=invalid_state")

    try:
        tokens = httpx.post("https://oauth2.googleapis.com/token", data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri,
            "grant_type": "authorization_code",
        }, timeout=30).json()
        id_token = tokens.get("id_token")
        if not id_token:
            raise ValueError(tokens.get("error_description", "token exchange failed"))

        info = httpx.get("https://oauth2.googleapis.com/tokeninfo",
                         params={"id_token": id_token}, timeout=30).json()
        if info.get("aud") != settings.google_client_id:
            raise ValueError("id_token audience mismatch")
        email = info.get("email")
        if not email or info.get("email_verified") not in ("true", True):
            raise ValueError("email not verified")

        user = auth_service.upsert_google_user(
            db, email, info.get("name", ""), info.get("picture"), info.get("sub", ""))
        jwt_token = create_access_token(user.id, user.email)
    except SQLAlchemyError:
        raise  # let the global handler return a clean 503
    except Exception as exc:  # noqa: BLE001
        from urllib.parse import quote
        return RedirectResponse(f"/login.html?auth_error={quote(str(exc))}")

    return RedirectResponse(f"/login.html#token={jwt_token}")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=204)
def logout():
    # JWT is stateless; client discards the token. Server-side revocation list
    # lands with refresh-token support in a later phase.
    return None
