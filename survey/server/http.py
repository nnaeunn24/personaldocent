"""HTTP boundary for the local proxy and Vercel Python function."""

import json
import os
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .attempts import attempt_request
from .storage import HostedStore, LocalStore
from .study import (
    CONTEXT_SURVEY_VERSION, CURRENT_SURVEY_VERSION, SESSION_ID, StudyError, clean_draft,
    consent_version, hosted_context_disclosure, initial_state, mode, now, presentations_for,
    public_state, survey_version, validate_complete, validate_ready,
)


def handle(body, authorization, country=""):
    action = body.get("action")
    attempt = action in ("open_attempt", "prepare_attempt", "preview_attempt", "submit_attempt")
    if not attempt and action not in ("start", "consent", "save", "prepare", "reveal", "finish"):
        raise StudyError("요청을 확인해 주세요.")
    current_mode = mode()
    if body.get("mode", current_mode) != current_mode or (current_mode == "development" and authorization):
        raise StudyError("설문 화면과 서버의 실행 모드가 일치하지 않습니다.", 503)
    if survey_version() not in (CURRENT_SURVEY_VERSION, CONTEXT_SURVEY_VERSION):
        raise StudyError("설문 버전 설정을 확인해 주세요.", 503)
    version = consent_version()
    if (not version or (current_mode == "research" and version.lower().startswith("dev"))
            or (action in ("start", "consent", "open_attempt") and body.get("consentVersion", version) != version)):
        raise StudyError("연구 참여 안내 버전 설정을 확인해 주세요.", 503)
    development = current_mode == "development" and not os.getenv("VERCEL")
    hosted_context = bool(hosted_context_disclosure())
    if not development and survey_version() == CONTEXT_SURVEY_VERSION and not hosted_context:
        raise StudyError("감상 맥락 참여 안내와 처리 조건을 확인해 주세요.", 503)
    if hosted_context and os.getenv("VERCEL") and country != "KR":
        raise StudyError("한국 내 만 18세 이상 참가자만 참여할 수 있습니다.", 403)
    allow_context = development or hosted_context
    if development:
        owner = body.get("session", "")
        if not isinstance(owner, str) or not SESSION_ID.fullmatch(owner):
            raise StudyError("개발 세션이 올바르지 않습니다.", 401)
        store = LocalStore(owner)
    elif current_mode in ("pilot", "research"):
        store = HostedStore(authorization)
    else:
        raise StudyError("설문 저장소를 설정해 주세요.", 503)
    if attempt:
        return attempt_request(store, action, body, version, development=development, hosted_context=hosted_context)
    if hosted_context:
        raise StudyError("설문 화면을 새로고침해 주세요.", 409)
    if action == "start":
        return public_state(store.operation("start", draft=initial_state()))
    row = store.operation("get")
    if not row:
        raise StudyError("설문 세션을 먼저 시작해 주세요.", 404)
    if row["status"] == "completed":
        return public_state(row)
    if row.get("attempt_id"):
        raise StudyError("설문 화면을 새로고침해 주세요.", 409)
    if action == "consent":
        if body.get("consent") is not True or body.get("consentVersion") != version:
            raise StudyError("연구 참여 동의를 확인해 주세요.")
        previous = row["draft"]
        if previous.get("consent") and previous["step"] != "consent":
            return public_state(row)
        if body.get("revision") != row["revision"] or previous["step"] != "consent":
            raise StudyError("응답 상태가 변경되었습니다. 다시 불러와 주세요.", 409)
        # The existing draft JSON preserves the server timestamp without changing hosted schemas.
        draft = {**previous, "step": "why", "consent": True}
        if previous.get("consent_version") != version or not previous.get("consent_at"):
            draft.update(consent_version=version, consent_at=now())
        return persist(store, "save", revision=row["revision"], draft=draft)
    if body.get("revision") != row["revision"]:
        # A save can commit just before a lost response or page reload.
        revision = body.get("revision")
        if (action == "save" and type(revision) is int and revision + 1 == row["revision"]
                and not row.get("evaluation_locked_at")
                and clean_draft(body["draft"], row["draft"], bool(row["presentations"]),
                                allow_context=allow_context) == row["draft"]):
            return public_state(row)
        raise StudyError("다른 화면에서 응답이 변경되었습니다. 다시 불러와 주세요.", 409)
    if row.get("evaluation_locked_at"):
        if action != "finish":
            raise StudyError("이미 확정된 평가 응답입니다. 현재 화면을 다시 불러와 주세요.", 409)
        score = body.get("serviceIntent")
        if type(score) is not int or not 1 <= score <= 7:
            raise StudyError("서비스 이용의도 응답을 선택해 주세요.")
        return persist(store, action, revision=row["revision"], service_intent=score)
    if action == "finish":
        raise StudyError("최종 비교 평가를 먼저 확정해 주세요.")
    prepared = bool(row["presentations"])
    draft = clean_draft(body["draft"], row["draft"], prepared,
                        allow_profile_change=action == "prepare", allow_context=allow_context)
    payload = {"revision": row["revision"], "draft": draft}
    if action == "prepare":
        validate_ready(draft)
        context = body.get("context", "") if allow_context else ""
        if context is not None and (not isinstance(context, str) or len(context) > 500):
            raise StudyError("감상 맥락은 500자까지 입력할 수 있습니다.")
        personal = next((item for item in row["presentations"] if item["condition"] == "personalized"), None)
        same_profile = draft["profile"] == row["draft"]["profile"]
        keep_context = context is None
        context = context if context and context.strip() else ""
        signature = None
        if development:
            context = context.strip()
            signature = hmac.digest(store.owner.encode(), f"{store.owner}\0{context}".encode(), "sha256").hex()
        same_context = keep_context or not allow_context
        if development and personal:
            same_context = same_context or hmac.compare_digest(personal.get("context_signature", ""), signature)
        if prepared and same_profile and same_context:
            action = "save"
        else:
            if prepared and keep_context and row.get("context_used"):
                raise StudyError("변경된 감상 방식과 함께 사용할 이야기를 다시 입력하거나 건너뛰어 주세요.")
            if prepared and body.get("confirmChange") is not True:
                return {"confirmationRequired": True}
            presentations = presentations_for(row["group_id"], draft["profile"], context)
            for index, item in enumerate(presentations):
                if item["condition"] == "personalized":
                    if signature is not None:
                        item["context_signature"] = signature
                    if prepared:
                        letter = item["explanation_label"]
                        draft["ratings"][letter] = {}
                        draft["timings"][letter] = {}
                elif prepared:
                    presentations[index] = row["presentations"][index]
            if prepared:
                draft.update(preferred="", reason="")
            payload.update(presentations=presentations, context_used=bool(context))
        draft["step"] = "viewA"
    if action == "reveal":
        if row["draft"]["step"] != "final" or draft["step"] != "final":
            raise StudyError("최종 비교 평가를 먼저 확인해 주세요.")
        validate_complete(draft, row["presentations"])
        draft["step"] = "intent"
    return persist(store, action, **payload)


def persist(store, action, **payload):
    saved = store.operation(action, **payload)
    if saved.get("conflict"):
        raise StudyError("응답 상태가 변경되었습니다. 다시 불러와 주세요.", 409)
    return public_state(saved)


class SurveyHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        path = urlsplit(self.path).path
        lab = path == "/api/context-lab" and (
            mode() == "development" and not os.getenv("VERCEL") and os.getenv("SURVEY_CONTEXT_LAB") == "on"
            and self.client_address[0] == "127.0.0.1"
            and self.headers.get("Origin") in ("http://127.0.0.1:5173", "http://localhost:5173")
            and self.headers.get_content_type() == "application/json"
        )
        if path != "/api/survey" and not lab:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 32_768:
                raise StudyError("요청 크기를 확인해 주세요.")
            body = json.loads(self.rfile.read(length))
            if lab:
                from .context_lab import run

                response, status = run(body), 200
            else:
                response, status = handle(body, self.headers.get("Authorization", ""),
                                          self.headers.get("X-Vercel-IP-Country", "")), 200
        except StudyError as error:
            response, status = {"error": str(error)}, error.status
        except (KeyError, ValueError, TypeError, AttributeError):
            response, status = {"error": "설문 요청을 확인해 주세요."}, 400
        except Exception:
            response, status = {"error": "응답을 저장하지 못했습니다. 다시 시도해 주세요."}, 503
        data = json.dumps(response, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    from dotenv import load_dotenv
    from .study import ROOT

    load_dotenv(ROOT / ".env")
    ThreadingHTTPServer(("127.0.0.1", 8000), SurveyHandler).serve_forever()
