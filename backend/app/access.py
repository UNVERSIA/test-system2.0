"""Single-site pilot access. Run python -m app.access from backend to enroll users."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

ROLES = ("viewer", "operator", "admin")
PREFIX = "/api/access"
MONITOR = "/api/virtual-plant/monitor"
READ = {MONITOR, MONITOR+"/shift", "/api/virtual-plant/config"}
IDLE = 1800
LIFETIME = 28800


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=3,
                          maxmem=64*1024*1024, dklen=32).hex()


class User(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")
    role: Literal["viewer", "operator", "admin"]
    salt: str = Field(pattern=r"^[0-9a-f]{32}$")
    verifier: str = Field(pattern=r"^[0-9a-f]{64}$")


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site: str = Field(min_length=1, max_length=96)
    users: list[User] = Field(min_length=1, max_length=256)


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)


def enroll(name, role, password):
    if not 15 <= len(password) <= 256:
        raise ValueError("口令长度须在 15 到 256 个字符之间")
    salt = secrets.token_hex(16)
    return User(name=name, role=role, salt=salt, verifier=digest(password, salt))


class Access:
    def __init__(self, policy: Policy):
        self.site = policy.site
        self.users = {user.name:user for user in policy.users}
        if not self.site.strip() or len(self.users) != len(policy.users):
            raise ValueError("invalid access policy")
        self.sessions = {}
        self.attempts = deque()
        self.lock = threading.Lock()
        self.login_lock = threading.Lock()

    def _expire(self, now):
        for token, (_, created, seen) in list(self.sessions.items()):
            if now-created >= LIFETIME or now-seen >= IDLE:
                self.sessions.pop(token)

    def login(self, data: Login):
        with self.login_lock:
            now = time.monotonic()
            while self.attempts and now-self.attempts[0] >= 60:
                self.attempts.popleft()
            if len(self.attempts) >= 20:
                raise HTTPException(429, "登录尝试过于频繁，请稍后再试")
            user = self.users.get(data.name)
            check = user or next(iter(self.users.values()))
            valid = hmac.compare_digest(digest(data.password.get_secret_value(), check.salt), check.verifier)
            if not valid or not user:
                self.attempts.append(now)
                raise HTTPException(401, "账号或口令不正确")
            token = secrets.token_urlsafe(32)
            with self.lock:
                self._expire(now)
                if len(self.sessions) >= 256:
                    raise HTTPException(429, "在线会话已满")
                self.sessions[token] = (user, now, now)
            return dict(token=token, name=user.name, role=user.role, site=self.site)

    def resolve(self, token, logout=False):
        with self.lock:
            now = time.monotonic()
            self._expire(now)
            item = self.sessions.pop(token, None)
            if not item:
                return None
            user, created, _ = item
            if not logout:
                self.sessions[token] = (user, created, now)
            return user


def configured():
    filename = os.getenv("WATER_ACCESS_FILE")
    if filename is None:
        return None
    try:
        policy = Policy.model_validate_json(Path(filename).read_text("utf-8-sig"))
        return Access(policy)
    except (ValueError, OSError, ValidationError):
        raise RuntimeError("无法载入厂站访问配置，已停止启动") from None


def install(app: FastAPI):
    router = APIRouter(prefix=PREFIX)

    @router.get("/status")
    def status(request: Request):
        result = {"required": getattr(request.app.state, "access", None) is not None}
        if release := getattr(request.app.state, "release", None):
            result["release"] = release
        return result

    @router.post("/login")
    def login(data: Login, request: Request):
        access = getattr(request.app.state, "access", None)
        if not access:
            raise HTTPException(403, "未启用账号登录")
        return access.login(data)

    @router.post("/logout")
    def logout():
        return {"ok": True}

    @app.middleware("http")
    async def permissions(request: Request, call_next):
        access = getattr(request.app.state, "access", None)
        method, path = request.method, request.scope["path"]
        if access is None and "WATER_ACCESS_FILE" in os.environ:
            return JSONResponse({"detail":"访问控制未就绪"}, status_code=503)
        public = (method, path) in {("GET", PREFIX+"/status"), ("POST", PREFIX+"/login")}
        if access and method != "OPTIONS" and not public:
            auth = request.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            logout = method == "POST" and path == PREFIX+"/logout"
            user = access.resolve(token, logout=logout)
            if not user:
                return JSONResponse({"detail":"请登录或重新登录"}, status_code=401)
            request.state.user = user
            allowed = (method == "GET" and path in READ) or logout or (
                method == "POST" and path == MONITOR+"/review" and user.role == "operator")
            if user.role != "admin" and not allowed:
                return JSONResponse({"detail":"当前角色无权执行此操作"}, status_code=403)
        response = await call_next(request)
        if path == PREFIX+"/login" and response.status_code == 422:
            response = JSONResponse({"detail":"登录信息格式无效"}, status_code=422)
        if access:
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(router)


def main():
    parser = argparse.ArgumentParser(description="厂站账号维护，变更后重启服务")
    parser.add_argument("path", type=Path)
    parser.add_argument("site")
    parser.add_argument("name")
    parser.add_argument("role", choices=(*ROLES, "remove"))
    args = parser.parse_args()
    file = args.path
    users = []
    if file.exists():
        policy = Policy.model_validate_json(file.read_text("utf-8-sig"))
        if args.site != policy.site:
            raise SystemExit("厂站与原配置不一致")
        users = [u for u in policy.users if u.name != args.name]
    if args.role != "remove":
        password = getpass.getpass("输入新口令（15 至 256 个字符） ")
        if password != getpass.getpass("再次输入口令 "):
            raise SystemExit("两次输入不一致")
        users.append(enroll(args.name, args.role, password))
    policy = Policy(site=args.site, users=users)
    Access(policy)
    tmp = file.with_name(file.name+".tmp")
    with tmp.open("x", encoding="utf8") as handle:
        handle.write(policy.model_dump_json(indent=2))
    tmp.replace(file)
    print("配置已更新，重启服务后生效。")


if __name__ == "__main__":
    main()
