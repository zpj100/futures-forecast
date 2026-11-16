"""本地登录鉴权（v3.0.0）。

- 账号密码存本地 SQLite 的 users 表：密码 PBKDF2-HMAC-SHA256 加盐哈希，绝不存明文。
- token 用 HMAC-SHA256 签名（密钥落盘到 data/.auth_secret，重启后仍有效），26 小时有效。
- 内置账号 admin / admin@123456（首次初始化写入）。
- 无注册接口：只允许 admin 在「设置-用户管理」新增用户。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from . import store
from .config import DATA_DIR

TOKEN_TTL = 26 * 3600          # 26 小时（秒）
PBKDF2_ITERS = 120_000
ADMIN_USER = "admin"
ADMIN_PASS = "admin@123456"

_SECRET_PATH = DATA_DIR / ".auth_secret"


def _secret() -> bytes:
    try:
        if not _SECRET_PATH.exists():
            _SECRET_PATH.write_bytes(secrets.token_bytes(32))
        return _SECRET_PATH.read_bytes()
    except Exception:  # pragma: no cover - 极端文件系统问题
        return hashlib.sha256(b"futures-forecast-fallback-secret").digest()


def hash_pwd(password: str) -> tuple[str, str]:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"),
                             bytes.fromhex(salt), PBKDF2_ITERS)
    return salt, dk.hex()


def verify_pwd(password: str, salt: str, expected: str) -> bool:
    try:
        dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"),
                                 bytes.fromhex(salt), PBKDF2_ITERS)
        return hmac.compare_digest(dk.hex(), (expected or "").lower())
    except Exception:
        return False


def seed_admin() -> None:
    """首次运行写入内置 admin；已存在则不改动（保留用户改过的密码）。"""
    if store.get_user(ADMIN_USER) is None:
        salt, digest = hash_pwd(ADMIN_PASS)
        store.add_user(ADMIN_USER, salt, digest, True)


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue(username: str, is_admin: bool) -> str:
    payload = {"u": username,
               "a": 1 if is_admin else 0,
               "e": int(time.time()) + TOKEN_TTL}
    body = _b64e(json.dumps(payload, separators=(",", ":"),
                            ensure_ascii=False).encode("utf-8"))
    sig = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return body + "." + sig


def verify(token: str | None) -> dict | None:
    """校验 token；返回 {'u','a','e'} 或 None。"""
    if not token or not isinstance(token, str):
        return None
    try:
        body, sig = token.split(".", 1)
        expected = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_b64d(body).decode("utf-8"))
        if int(payload["e"]) < int(time.time()):
            return None
        return {"u": str(payload["u"]), "a": int(payload.get("a", 0)),
                "e": int(payload["e"])}
    except Exception:
        return None


def login(username: str, password: str) -> tuple[bool, dict]:
    """本地校验账号密码；成功返回 (True, {token,username,is_admin,expires})。"""
    row = store.get_user((username or "").strip())
    if row is None or not verify_pwd(password or "", row["salt"], row["pwd_hash"]):
        return False, {"error": "账号或密码错误"}
    is_admin = bool(row["is_admin"])
    return True, {"token": issue(row["username"], is_admin),
                  "username": row["username"], "is_admin": is_admin,
                  "expires_in": TOKEN_TTL}
