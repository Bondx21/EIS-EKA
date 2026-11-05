"""Single-admin authentication. Passwords and session tokens are never persisted."""
import base64
import hashlib
import hmac
import os
import secrets
import threading
import time
import json
from collections import OrderedDict, deque
from datetime import datetime, timezone

from fastapi import HTTPException
from departments import normalize_departments

ITERATIONS = 600_000


def make_password_hash(password: str) -> str:
    salt = secrets.token_bytes(24)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        ITERATIONS, base64.urlsafe_b64encode(salt).decode(), base64.urlsafe_b64encode(digest).decode()
    )


def parse_password_hash(value: str):
    try:
        algorithm, rounds, salt, digest = value.split("$")
        count = int(rounds)
        salt_bytes = base64.b64decode(salt, altchars=b"-_", validate=True)
        digest_bytes = base64.b64decode(digest, altchars=b"-_", validate=True)
        if algorithm != "pbkdf2_sha256" or not ITERATIONS <= count <= 2_000_000 or len(salt_bytes) < 16 or len(digest_bytes) != 32:
            return None
        return count, salt_bytes, digest_bytes
    except (ValueError, TypeError):
        return None


class AdminAuth:
    def __init__(self):
        self.username = os.getenv("ADMIN_USERNAME", "").strip()
        self.password_hash = parse_password_hash(os.getenv("ADMIN_PASSWORD_HASH", ""))
        self.ttl = max(300, min(int(os.getenv("ADMIN_SESSION_SECONDS", "3600")), 86400))
        self.lock = threading.RLock()
        self.sessions = {}
        self.attempts = OrderedDict()
        self.global_attempts = deque()

    def require_config(self):
        if not self.username or self.password_hash is None:
            raise HTTPException(503, "Admin sign-in is not configured on this server.")

    @staticmethod
    def iso(timestamp):
        return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()

    def login(self, username: str, password: str, peer: str):
        self.require_config()
        with self.lock:
            now = time.time()
            floor = now - 300
            while self.global_attempts and self.global_attempts[0] < floor:
                self.global_attempts.popleft()
            bucket = self.attempts.pop(peer, deque())
            while bucket and bucket[0] < floor:
                bucket.popleft()
            self.attempts[peer] = bucket
            if len(bucket) >= 5 or len(self.global_attempts) >= 100:
                raise HTTPException(429, "Too many sign-in attempts. Wait five minutes and try again.", headers={"Retry-After": "300"})
            bucket.append(now)
            self.global_attempts.append(now)
            while len(self.attempts) > 1024:
                self.attempts.popitem(last=False)
            rounds, salt, expected = self.password_hash
            actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
            user_ok = hmac.compare_digest(hashlib.sha256(username.encode()).digest(), hashlib.sha256(self.username.encode()).digest())
            pass_ok = hmac.compare_digest(actual, expected)
            if not (user_ok and pass_ok):
                raise HTTPException(401, "The admin ID or password is incorrect.")
            self.sessions = {key: value for key, value in self.sessions.items() if value > now}
            if len(self.sessions) >= 128:
                self.sessions.pop(min(self.sessions, key=self.sessions.get))
            token = secrets.token_urlsafe(32)
            expires = now + self.ttl
            self.sessions[hashlib.sha256(token.encode()).digest()] = expires
            return {"access_token": token, "token_type": "bearer", "username": self.username, "expires_at": self.iso(expires)}

    def require(self, authorization: str | None):
        self.require_config()
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "Admin sign-in is required.", headers={"WWW-Authenticate": "Bearer"})
        token = authorization[7:]
        if len(token) > 256:
            raise HTTPException(401, "Your admin session is invalid. Sign in again.")
        key = hashlib.sha256(token.encode()).digest()
        with self.lock:
            expires = self.sessions.get(key, 0)
            if expires <= time.time():
                self.sessions.pop(key, None)
                raise HTTPException(401, "Your admin session has expired or is invalid. Sign in again.", headers={"WWW-Authenticate": "Bearer"})
            return {"username": self.username, "expires_at": self.iso(expires)}

    def logout(self, authorization: str | None):
        self.require(authorization)
        with self.lock:
            self.sessions.pop(hashlib.sha256(authorization[7:].encode()).digest(), None)
        return {"status": "logged_out"}


class ReaderAuth(AdminAuth):
    """Configured department readers; credentials never enter the source database."""
    def __init__(self):
        super().__init__()
        self.accounts = {}
        self.principals = {}
        self.configuration_error = False
        try:
            raw = json.loads(os.getenv('READER_ACCOUNTS_JSON', '[]'))
            if not isinstance(raw, list) or len(raw) > 100:
                raise ValueError('Invalid reader configuration')
            for account in raw:
                if not isinstance(account, dict) or set(account) != {'username', 'password_hash', 'department_ids'}:
                    raise ValueError('Invalid reader account')
                username = account['username']
                parsed = parse_password_hash(account['password_hash'])
                if not isinstance(username, str) or not 1 <= len(username) <= 80 or username.strip() != username or parsed is None or username in self.accounts:
                    raise ValueError('Invalid reader account')
                self.accounts[username] = (parsed, normalize_departments(account['department_ids']))
            self.ttl = max(300, min(int(os.getenv('READER_SESSION_SECONDS', '3600')), 86400))
        except (ValueError, TypeError, KeyError):
            self.accounts = {}
            self.configuration_error = True

    def require_config(self):
        if not self.accounts:
            raise HTTPException(503, 'Department reader sign-in is not configured on this server.')

    def login(self, username, password, peer):
        self.require_config()
        with self.lock:
            selected = username if username in self.accounts else next(iter(self.accounts))
            self.username = selected
            self.password_hash, ids = self.accounts[selected]
            # Proxy peers can be shared. Keep a per-account/peer bucket plus the
            # global cap so one employee's successful logins do not lock others.
            bucket_account = selected if username in self.accounts else '<unknown>'
            bucket_peer = peer + ':' + hashlib.sha256(bucket_account.encode()).hexdigest()[:16]
            result = super().login(username, password, bucket_peer)
            result.update(role='reader', department_ids=list(ids))
            key = hashlib.sha256(result['access_token'].encode()).digest()
            self.principals[key] = {'username': selected, 'role': 'reader', 'department_ids': list(ids)}
            self.principals = {key: value for key, value in self.principals.items() if key in self.sessions}
            return result

    def require(self, authorization):
        with self.lock:
            session = super().require(authorization)
            key = hashlib.sha256(authorization[7:].encode()).digest()
            principal = self.principals.get(key)
            if principal is None:
                raise HTTPException(401, 'Your department session is invalid. Sign in again.')
            return {**principal, 'expires_at': session['expires_at']}

    def logout(self, authorization):
        with self.lock:
            result = super().logout(authorization)
            self.principals.pop(hashlib.sha256(authorization[7:].encode()).digest(), None)
            return result


class UploadBodyTooLarge(Exception):
    pass


class AdminNoStore:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith(("/api/admin/", "/api/access/")):
            return await self.app(scope, receive, send)

        async def no_store(message):
            if message["type"] == "http.response.start":
                message["headers"] = [(key, value) for key, value in message.get("headers", []) if key.lower() != b"cache-control"] + [(b"cache-control", b"no-store")]
            await send(message)
        await self.app(scope, receive, no_store)


class SourceBodyGuard:
    """Reject unauthenticated/oversized uploads before the multipart parser runs."""
    def __init__(self, app, auth: AdminAuth, max_bytes=11 * 1024 * 1024):
        self.app = app
        self.auth = auth
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST" or not scope.get("path", "").startswith("/api/admin/sources/"):
            return await self.app(scope, receive, send)
        from starlette.responses import JSONResponse
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        try:
            self.auth.require(headers.get(b"authorization", b"").decode("latin1"))
            length = headers.get(b"content-length")
            if length is not None and (not length.isdigit() or int(length) > self.max_bytes):
                raise UploadBodyTooLarge()
        except HTTPException as exc:
            return await JSONResponse({"detail": exc.detail}, exc.status_code, headers=exc.headers)(scope, receive, send)
        except UploadBodyTooLarge:
            return await JSONResponse({"detail": "Source request exceeds the upload size limit."}, 413)(scope, receive, send)
        total = 0
        started = False

        async def bounded_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > self.max_bytes:
                # FastAPI preserves HTTPException status while wrapping arbitrary
                # parser exceptions as a generic 400.
                raise HTTPException(413, "Source request exceeds the upload size limit.")
            return message

        async def tracked_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, bounded_receive, tracked_send)
        except UploadBodyTooLarge:
            if started:
                raise
            await JSONResponse({"detail": "Source request exceeds the upload size limit."}, 413)(scope, receive, send)
