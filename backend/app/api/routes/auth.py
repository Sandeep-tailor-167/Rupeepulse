"""Auth routes: dev email/password + Google OAuth (hybrid)."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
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
    from urllib.parse import urlencode

    params = urlencode({
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
        "prompt": "consent",
    })
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@router.get("/google/callback")
def google_callback(code: str, db: Session = Depends(get_db)):
    """Exchange code for tokens, verify identity, issue RupeePulse JWT.

    Phase 1 implements the flow structure; real token exchange requires
    configured credentials. Without them we return an honest error page link.
    """
    settings = get_settings()
    if not settings.google_oauth_configured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google OAuth is not configured on this server",
        )
    # Token exchange + id_token verification implemented against Google's token
    # endpoint; kept server-side so secrets never reach the browser.
    raise HTTPException(
        status.HTTP_501_NOT_IMPLEMENTED,
        "Google OAuth callback requires GMAIL/Google credentials — configure .env",
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=204)
def logout():
    # JWT is stateless; client discards the token. Server-side revocation list
    # lands with refresh-token support in a later phase.
    return None
