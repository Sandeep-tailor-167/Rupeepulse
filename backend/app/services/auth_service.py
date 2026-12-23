"""Authentication service: dev email/password + Google identity."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.database.models import OAuthConnection, OAuthProvider, User


class AuthError(Exception):
    pass


def register_user(db: Session, email: str, password: str, display_name: str = "") -> User:
    email = email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise AuthError("Email already registered")
    user = User(
        email=email,
        display_name=display_name or email.split("@")[0],
        password_hash=hash_password(password),
        profile_status="INITIAL",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def login_user(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or user.password_hash is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password")
    if not user.is_active:
        raise AuthError("Account disabled")
    return user


def upsert_google_user(db: Session, email: str, display_name: str, avatar_url: str | None, sub: str) -> User:
    """Find or create a user from a verified Google identity."""
    email = email.strip().lower()
    conn = db.scalar(
        select(OAuthConnection).where(
            OAuthConnection.provider == OAuthProvider.google,
            OAuthConnection.provider_sub == sub,
        )
    )
    if conn is not None:
        user = db.get(User, conn.user_id)
        if user is None:
            raise AuthError("Linked user missing")
    else:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, display_name=display_name or email.split("@")[0],
                        avatar_url=avatar_url, profile_status="INITIAL")
            db.add(user)
            db.flush()
        conn = OAuthConnection(user_id=user.id, provider=OAuthProvider.google, provider_sub=sub)
        db.add(conn)

    if display_name and user.display_name != display_name:
        user.display_name = display_name
    if avatar_url:
        user.avatar_url = avatar_url
    db.commit()
    db.refresh(user)
    return user
