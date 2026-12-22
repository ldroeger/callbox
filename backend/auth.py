import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

import audit
import db as database

ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 24 * 7

ENV_ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ENV_ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")

WEAK_SECRETS = {"", "changeme", "change-this-secret"}


def _load_secret_key() -> str:
    """
    SECRET_KEY aus der Umgebung, sonst einmalig zufällig erzeugen und im
    Datenverzeichnis ablegen – damit Tokens Neustarts überleben und niemals
    mit einem bekannten Standardschlüssel signiert wird.
    """
    env = os.environ.get("SECRET_KEY", "")
    if env not in WEAK_SECRETS:
        return env
    path = os.path.join(os.path.dirname(database.DB_PATH), ".secret_key")
    try:
        with open(path) as f:
            key = f.read().strip()
            if key:
                return key
    except OSError:
        pass
    key = secrets.token_urlsafe(48)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(key)
    os.chmod(path, 0o600)
    return key


SECRET_KEY = _load_secret_key()
bearer = HTTPBearer()


# ─── Passwort-Hashing (PBKDF2, ohne Zusatzpakete) ────────────────────────────

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2${salt}${digest}"


def _check_hash(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return hmac.compare_digest(test, digest)


def current_username() -> str:
    admin = database.get_admin()
    return admin["username"] if admin else ENV_ADMIN_USER


def uses_default_password() -> bool:
    return database.get_admin() is None and ENV_ADMIN_PASS in ("admin", "admin123", "")


def verify_login(username: str, password: str) -> bool:
    admin = database.get_admin()
    if admin:
        user_ok = hmac.compare_digest(username, admin["username"])
        pass_ok = _check_hash(password, admin["password_hash"])
    else:
        user_ok = hmac.compare_digest(username, ENV_ADMIN_USER)
        pass_ok = hmac.compare_digest(password, ENV_ADMIN_PASS)
    return user_ok and pass_ok


def create_token(username: str) -> str:
    expire = datetime.utcnow() + timedelta(hours=TOKEN_EXPIRE_HOURS)
    return jwt.encode({"sub": username, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def require_auth(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Sitzung abgelaufen – bitte neu anmelden")
    # Nach einer Umbenennung des Admins sind alte Tokens ungültig.
    if payload.get("sub") != current_username():
        raise HTTPException(status_code=401, detail="Sitzung abgelaufen – bitte neu anmelden")
    audit.note(actor=payload["sub"])
    return payload["sub"]
