"""Transactional development storage and production RPC client."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from .study import ROOT, StudyError, initial_state, mode, next_block, now, survey_version


def request_json(url, key, token=None, body=None):
    payload = None if body is None else json.dumps(body).encode()
    headers = {"apikey": key, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=payload, headers=headers)
    with urlopen(request, timeout=12) as response:
        return json.load(response)


class HostedStore:
    def __init__(self, authorization):
        self.url = os.getenv("SURVEY_SUPABASE_URL", "").strip().rstrip("/")
        self.key = os.getenv("SURVEY_SUPABASE_SERVICE_ROLE_KEY", "").strip()
        browser_url = os.getenv("VITE_SUPABASE_URL", "").strip().rstrip("/")
        if (not self.key or not self.url.startswith("https://") or not urlsplit(self.url).hostname
                or (browser_url and browser_url != self.url)):
            raise StudyError("Supabase 연결 설정을 확인해 주세요.", 503)
        if not authorization.startswith("Bearer "):
            raise StudyError("익명 세션을 확인해 주세요.", 401)
        try:
            user = request_json(self.url + "/auth/v1/user", self.key, authorization[7:])
        except HTTPError as error:
            if error.code in (401, 403):
                raise StudyError("익명 세션이 만료되었습니다.", 401) from error
            raise StudyError(f"Supabase 인증을 확인하지 못했습니다. (HTTP {error.code})", 503) from None
        except (URLError, TimeoutError, ValueError):
            raise StudyError("Supabase 인증 서버에 연결하지 못했습니다.", 503) from None
        if not user.get("is_anonymous"):
            raise StudyError("이 설문에는 익명 세션이 필요합니다.", 403)
        self.owner = user["id"]

    def operation(self, action, **payload):
        try:
            return request_json(self.url + "/rest/v1/rpc/survey_session", self.key, body={
                "p_owner": self.owner, "p_version": survey_version(),
                "p_mode": mode(), "p_action": action, "p_payload": payload,
            })
        except HTTPError as error:
            raise StudyError(f"Supabase 응답 저장 요청에 실패했습니다. (HTTP {error.code})", 503) from None
        except (URLError, TimeoutError, ValueError):
            raise StudyError("Supabase 저장 서버에 연결하지 못했습니다.", 503) from None


class LocalStore:
    def __init__(self, owner):
        self.version = survey_version()
        self.owner = f"{self.version}:{owner}"
        location = Path(os.getenv("SURVEY_DEV_DB", str(ROOT / ".local/dev.sqlite")))
        location.parent.mkdir(parents=True, exist_ok=True)
        self.location = location

    def operation(self, action, **payload):
        with closing(sqlite3.connect(self.location)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (owner TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS versioned_allocation (version TEXT PRIMARY KEY, remaining TEXT NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            saved = db.execute("SELECT value FROM sessions WHERE owner=?", (self.owner,)).fetchone()
            row = json.loads(saved[0]) if saved else None
            if row is None:
                if action != "start":
                    raise StudyError("설문 세션을 먼저 시작해 주세요.", 404)
                block = db.execute("SELECT remaining FROM versioned_allocation WHERE version=?", (self.version,)).fetchone()
                remaining = (json.loads(block[0]) if block else []) or next_block()
                row = {"group_id": remaining.pop(), "revision": 0, "draft": initial_state(),
                       "presentations": [], "status": "in_progress", "started_at": now()}
                db.execute("INSERT OR REPLACE INTO versioned_allocation VALUES (?, ?)", (self.version, json.dumps(remaining)))
            elif action in ("save", "prepare", "reveal", "finish"):
                if row["status"] == "completed":
                    return row
                locked = bool(row.get("evaluation_locked_at"))
                if payload["revision"] != row["revision"] or locked != (action == "finish"):
                    return {"conflict": True}
                if action != "finish":
                    row["draft"] = payload["draft"]
                row["revision"] += 1
                if action == "prepare":
                    row["presentations"] = payload["presentations"]
                    row["context_used"] = payload["context_used"]
                if action == "reveal":
                    row["evaluation_locked_at"] = now()
                if action == "finish":
                    row["service_intent"] = payload["service_intent"]
                    row["status"] = "completed"
                    row["completed_at"] = now()
            db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?)", (self.owner, json.dumps(row)))
            return row
