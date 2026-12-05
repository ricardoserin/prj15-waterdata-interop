# Cliente HTTP de la API. El token de acceso vive en memoria de la sesión de Streamlit;
# el refresh viaja en la cookie httpOnly que el propio cliente httpx conserva.
from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx


class ApiError(Exception):
    """Error de la API con el detalle que devuelve FastAPI."""

    def __init__(self, status: int, detail: Any, request_id: str | None = None):
        self.status = status
        self.detail = detail
        self.request_id = request_id
        super().__init__(_describe(detail, status))


def _describe(detail: Any, status: int) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if isinstance(item, dict):
                msg = item.get("msg") or json.dumps(item, ensure_ascii=False)
                loc = ".".join(str(p) for p in item.get("loc", ())[1:])
                parts.append(f"{loc}: {msg}" if loc else msg)
            else:
                parts.append(str(item))
        return " · ".join(parts) or f"Error {status}"
    if detail is None:
        return f"Error {status}"
    return json.dumps(detail, ensure_ascii=False)[:300]


class Api:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0):
        self.base_url = (base_url or os.environ.get("API_URL", "http://localhost:8000")).rstrip("/")
        self.http = httpx.Client(base_url=self.base_url, timeout=timeout, follow_redirects=False)
        self.token: str | None = None
        self.expires_at: float = 0.0

    # ------------------------------------------------------------------ auth
    def login(self, username: str, password: str) -> dict:
        r = self.http.post("/api/auth/login", json={"username": username, "password": password})
        self._raise(r)
        data = r.json()
        self._store(data)
        return data

    def refresh(self) -> bool:
        r = self.http.post("/api/auth/refresh")
        if r.status_code >= 400:
            self.token = None
            return False
        self._store(r.json())
        return True

    def logout(self) -> None:
        try:
            if self.token:
                self.http.post("/api/auth/logout", headers=self._headers())
        except httpx.HTTPError:
            pass
        finally:
            self.token = None
            self.expires_at = 0.0

    def _store(self, data: dict) -> None:
        self.token = data.get("access_token")
        self.expires_at = time.time() + float(data.get("expires_in", 900)) - 30.0

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    # --------------------------------------------------------------- request
    def request(self, method: str, path: str, timeout: float | None = None, **kwargs) -> httpx.Response:
        if self.token and time.time() >= self.expires_at:
            self.refresh()
        response = self.http.request(method, path, headers=self._headers(), timeout=timeout, **kwargs)
        if response.status_code == 401 and self.token:
            if self.refresh():
                response = self.http.request(method, path, headers=self._headers(), timeout=timeout, **kwargs)
        self._raise(response)
        return response

    @staticmethod
    def _raise(response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        detail: Any = None
        try:
            payload = response.json()
            detail = payload.get("detail", payload) if isinstance(payload, dict) else payload
        except ValueError:
            detail = response.text[:300] or response.reason_phrase
        raise ApiError(response.status_code, detail, response.headers.get("x-request-id"))

    # ---------------------------------------------------------------- verbs
    def get(self, path: str, params: dict | None = None) -> Any:
        return self.request("GET", path, params=_clean(params)).json()

    def post(self, path: str, body: Any = None, params: dict | None = None, timeout: float | None = None) -> Any:
        response = self.request("POST", path, json=body, params=_clean(params), timeout=timeout)
        return response.json() if response.content else None

    def post_multipart(self, path: str, files: dict, data: dict, timeout: float | None = None) -> Any:
        response = self.request("POST", path, files=files, data={k: str(v) for k, v in data.items() if v is not None}, timeout=timeout)
        return response.json() if response.content else None

    def patch(self, path: str, body: Any = None) -> Any:
        return self.request("PATCH", path, json=body).json()

    def put(self, path: str, body: Any = None) -> Any:
        return self.request("PUT", path, json=body).json()

    def get_bytes(self, path: str, params: dict | None = None, timeout: float | None = None) -> tuple[bytes, str | None]:
        response = self.request("GET", path, params=_clean(params), timeout=timeout)
        return response.content, response.headers.get("content-disposition")

    def post_bytes(self, path: str, body: Any) -> bytes:
        return self.request("POST", path, json=body).content


def _clean(params: dict | None) -> dict | None:
    if not params:
        return None
    out = {}
    for key, value in params.items():
        if value is None or value == "":
            continue
        if isinstance(value, bool):
            out[key] = "true" if value else "false"
        else:
            out[key] = value
    return out or None
