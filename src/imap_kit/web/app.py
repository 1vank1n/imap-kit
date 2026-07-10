"""FastAPI-приложение: тонкий loopback-слой поверх операций imap-kit.

Архитектура «Python-сайдкар»: фронт (браузер или Tauri-webview) ходит на
127.0.0.1 с shared-токеном. Учётные данные передаются в теле запроса и живут
только в процессе; наружу порт не биндится (см. `imap-kit serve`).
"""

from __future__ import annotations

import secrets
import tempfile
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from imap_kit import __version__
from imap_kit.backends.imap import ImapBackend
from imap_kit.errors import (
    AuthenticationError,
    BackendConnectionError,
    ConfirmationRequired,
    FolderError,
    ImapKitError,
    UidValidityChanged,
)
from imap_kit.operations import (
    apply_cleanup,
    audit,
    backup,
    measure_size,
    plan_cleanup,
)
from imap_kit.operations.cleanup import CleanupCandidate, CleanupPlan
from imap_kit.registry import describe as registry_describe
from imap_kit.utils import cutoff_by_years
from imap_kit.web.frontend import FRONTEND_HTML


class Connection(BaseModel):
    host: str
    user: str
    password: str
    port: int = 993
    ssl: bool = True


class AuditRequest(Connection):
    folder: str = "Archive"
    top: int = 30


class BackupRequest(Connection):
    out: str
    folder: str | None = None


class PlanRequest(Connection):
    folder: str
    with_attachments: bool = False
    older_than_years: int | None = None
    older_than_date: str | None = None
    min_size_mb: float = 0
    exclude_emails: list[str] = Field(default_factory=list)
    exclude_scope: str = "participants"


class ApplyRequest(Connection):
    folder: str
    uidvalidity: int | None = None
    uids: list[str]
    confirm: str = ""
    max_delete: int | None = None
    expunge: bool = True


def _run[T](op: Callable[[], T]) -> T:
    """Выполнить операцию, отобразив ImapKit-ошибки в HTTP-коды."""
    try:
        return op()
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BackendConnectionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ConfirmationRequired as exc:
        raise HTTPException(status_code=412, detail=str(exc)) from exc
    except UidValidityChanged as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except FolderError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ImapKitError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _backend(conn: Connection) -> ImapBackend:
    return ImapBackend.connect(
        host=conn.host, user=conn.user, password=conn.password, port=conn.port, ssl=conn.ssl
    )


def _cutoff(years: int | None, iso_date: str | None) -> date | None:
    if iso_date:
        return date.fromisoformat(iso_date)
    if years is not None:
        return cutoff_by_years(years)
    return None


def create_app(token: str) -> FastAPI:
    app = FastAPI(title="imap-kit", docs_url=None, redoc_url=None)

    def auth(x_token: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_token, token):
            raise HTTPException(status_code=401, detail="invalid token")

    guarded = [Depends(auth)]

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return FRONTEND_HTML

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/describe", dependencies=guarded)
    def describe() -> dict[str, Any]:
        return registry_describe()

    @app.post("/api/size", dependencies=guarded)
    def size(req: Connection) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            backend = _backend(req)
            try:
                report = measure_size(backend)
            finally:
                backend.close()
            return {
                "total_messages": report.total_messages,
                "total_bytes": report.total_bytes,
                "total_human": report.total_human,
                "folders": [
                    {"folder": f.folder, "messages": f.messages, "size_human": f.size_human}
                    for f in report.folders
                ],
            }

        return _run(run)

    @app.post("/api/audit", dependencies=guarded)
    def audit_endpoint(req: AuditRequest) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            out_dir = Path(tempfile.mkdtemp(prefix="imap-kit-audit-"))
            backend = _backend(req)
            try:
                report = audit(backend, req.folder, out_dir, top=req.top)
            finally:
                backend.close()
            return {
                "folder": report.folder,
                "message_count": report.message_count,
                "total_human": report.total_human,
                "out_dir": report.out_dir,
                "top_bulk": [
                    {
                        "sender": b.sender,
                        "count": b.count,
                        "size_human": b.size_human,
                        "reasons": b.reasons,
                    }
                    for b in report.top_bulk
                ],
            }

        return _run(run)

    @app.post("/api/backup", dependencies=guarded)
    def backup_endpoint(req: BackupRequest) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            backend = _backend(req)
            try:
                result = backup(backend, req.out, folder=req.folder)
            finally:
                backend.close()
            return {
                "path": result.path,
                "total_exported": result.total_exported,
                "total_skipped": result.total_skipped,
            }

        return _run(run)

    @app.post("/api/cleanup/plan", dependencies=guarded)
    def cleanup_plan_endpoint(req: PlanRequest) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            backend = _backend(req)
            try:
                plan = plan_cleanup(
                    backend,
                    req.folder,
                    with_attachments=req.with_attachments,
                    older_than=_cutoff(req.older_than_years, req.older_than_date),
                    min_size_mb=req.min_size_mb,
                    exclude_emails=req.exclude_emails,
                    exclude_scope=req.exclude_scope,
                )
            finally:
                backend.close()
            return {
                "folder": plan.folder,
                "uidvalidity": plan.uidvalidity,
                "scanned": plan.scanned,
                "total_size": plan.total_size,
                "candidates": [
                    {
                        "uid": c.uid,
                        "date": c.date,
                        "sender": c.sender,
                        "subject": c.subject,
                        "size_human": c.size_human,
                        "reasons": c.reasons,
                    }
                    for c in plan.candidates
                ],
            }

        return _run(run)

    @app.post("/api/cleanup/apply", dependencies=guarded)
    def cleanup_apply_endpoint(req: ApplyRequest) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            plan = CleanupPlan(
                folder=req.folder,
                uidvalidity=req.uidvalidity,
                candidates=[
                    CleanupCandidate(
                        uid=uid,
                        folder=req.folder,
                        uidvalidity=req.uidvalidity,
                        sender="",
                        sender_name="",
                        date="",
                        subject="",
                        message_id="",
                        size_bytes=0,
                        has_attachment=False,
                    )
                    for uid in req.uids
                ],
            )
            backend = _backend(req)
            try:
                result = apply_cleanup(
                    backend,
                    plan,
                    confirm=req.confirm == "DELETE",
                    expunge=req.expunge,
                    max_delete=req.max_delete,
                )
            finally:
                backend.close()
            return {"folder": result.folder, "marked": result.marked, "expunged": result.expunged}

        return _run(run)

    return app
