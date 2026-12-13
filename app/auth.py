"""Autenticación JWT (HS256), hashing PBKDF2-HMAC-SHA256 y control de acceso por roles (RBAC)."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, WebSocket, status
from fastapi.security import OAuth2PasswordBearer
from sqlmodel import Session, select

from app.config import Settings, get_settings
from app.database import get_session
from app.models import RolUsuario, Usuario

_PBKDF2_ITERATIONS = 600_000
_PBKDF2_PREFIX = "pbkdf2_sha256"

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def hash_password(password: str) -> str:
    """Encripta la contraseña con PBKDF2-HMAC-SHA256 y salt criptográfico aleatorio."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"{_PBKDF2_PREFIX}${_PBKDF2_ITERATIONS}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifica una contraseña contra su hash PBKDF2 en tiempo constante."""
    try:
        scheme, iter_str, salt_b64, expected_dk_b64 = stored_hash.split("$", 3)
        if scheme != _PBKDF2_PREFIX:
            return False
        iterations = int(iter_str)
        salt = base64.b64decode(salt_b64)
        expected_dk = base64.b64decode(expected_dk_b64)
    except Exception:
        return False

    actual_dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual_dk, expected_dk)


def create_access_token(
    *,
    user_id: int,
    username: str,
    rol: str,
    negocio_id: int,
    settings: Settings,
) -> tuple[str, int]:
    """Genera un JWT firmado con HS256 y retorna (token, expires_in_seconds)."""
    now = int(time.time())
    expires_in = max(60, int(settings.jwt_expire_minutes) * 60)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "uid": user_id,
        "rol": rol,
        "negocio_id": negocio_id,
        "iat": now,
        "exp": now + expires_in,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(
        settings.jwt_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    sig_b64 = _b64url_encode(signature)
    return f"{header_b64}.{payload_b64}.{sig_b64}", expires_in


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Valida la firma HS256 y expiración de un JWT."""
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación inválido.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        settings.jwt_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()

    try:
        actual_sig = _b64url_decode(sig_b64)
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación malformado.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if header.get("alg") != "HS256" or not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firma del token de autenticación inválida.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    exp = payload.get("exp")
    if not isinstance(exp, int) or int(time.time()) >= exp:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación expirado.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not isinstance(payload, dict) or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Payload del token inválido.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Usuario:
    """Obtiene el usuario autenticado validando su estado y rol directamente en BD."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida (Authorization: Bearer <token>).",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token, settings)
    uid = payload.get("uid")
    username = payload.get("sub")

    usuario: Usuario | None = None
    if isinstance(uid, int):
        usuario = session.get(Usuario, uid)
    if usuario is None and isinstance(username, str):
        usuario = session.exec(select(Usuario).where(Usuario.username == username)).first()

    if not usuario or not usuario.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no válido o desactivado.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return usuario


def require_roles(*allowed_roles: RolUsuario) -> Callable[[Usuario], Usuario]:
    """Dependencia RBAC que exige que el usuario autenticado posea alguno de los roles indicados."""
    allowed_values = {role.value for role in allowed_roles}

    def _checker(current_user: Usuario = Depends(get_current_user)) -> Usuario:
        if current_user.rol not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Permisos insuficientes para el rol '{current_user.rol}'. "
                    f"Se requiere: {', '.join(sorted(allowed_values))}."
                ),
            )
        return current_user

    return _checker


def authenticate_websocket(
    websocket: WebSocket,
    session: Session,
    settings: Settings,
) -> Usuario | None:
    """Valida token JWT en WebSocket (?token=... o Authorization: Bearer) para ADMIN/CAJERO."""
    token = websocket.query_params.get("token")
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()

    if not token:
        return None

    try:
        payload = decode_access_token(token, settings)
    except HTTPException:
        return None

    uid = payload.get("uid")
    usuario = session.get(Usuario, uid) if isinstance(uid, int) else None
    if not usuario or not usuario.activo:
        return None
    if usuario.rol not in {RolUsuario.ADMIN.value, RolUsuario.CAJERO.value}:
        return None
    return usuario
