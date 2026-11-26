from __future__ import annotations

import hashlib
import ipaddress
import base64
import ctypes
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select


router = APIRouter(prefix="/api/workers", tags=["GPU sharing"])
_request_windows: dict[str, list[float]] = {}
_claim_lock = threading.Lock()


def _main():
    from backend import main
    return main


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InvitationDecision(StrictRequest):
    decision: Literal["approve", "reject"]


class EnrollmentRequest(StrictRequest):
    invitation_code: str = Field(min_length=20, max_length=128)
    worker_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    worker_secret: str = Field(min_length=32, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    gpu_name: str = Field(min_length=1, max_length=180)
    vram_mb: int = Field(default=0, ge=0, le=1_000_000)
    app_version: str = Field(default="0.1.0", max_length=40)


class LocalConnectRequest(StrictRequest):
    hub_url: str = Field(min_length=8, max_length=500)
    invitation_code: str = Field(min_length=20, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    access_client_id: str = Field(default="", max_length=500)
    access_client_secret: str = Field(default="", max_length=1000)


class AvailabilityRequest(StrictRequest):
    available: bool


class WorkerProgress(StrictRequest):
    progress: int = Field(ge=0, le=100)
    message: str = Field(min_length=1, max_length=255)


class WorkerFailure(StrictRequest):
    error: str = Field(min_length=1, max_length=3000)


def _config_path() -> Path:
    return _main().DATA_DIR / "worker-sharing.json"


def _read_config() -> dict[str, Any]:
    path = _config_path()
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(value, dict):
        return {}
    for field in ("worker_secret", "access_client_secret"):
        protected = value.pop(f"{field}_protected", None)
        if isinstance(protected, str) and protected:
            try:
                value[field] = _unprotect_secret(protected)
            except Exception:
                value[field] = ""
    return value


def _write_config(value: dict[str, Any]) -> None:
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    stored = {key: item for key, item in value.items() if key not in {"worker_secret", "access_client_secret"}}
    for field in ("worker_secret", "access_client_secret"):
        secret = str(value.get(field) or "")
        if secret:
            stored[f"{field}_protected"] = _protect_secret(secret)
    temporary.write_text(json.dumps(stored, indent=2), encoding="utf-8")
    temporary.replace(path)


def _hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _protect_secret(value: str) -> str:
    if os.name != "nt":
        return "plain:" + value
    raw = value.encode("utf-8")
    source = ctypes.create_string_buffer(raw, len(raw))
    source_blob = _DataBlob(len(raw), ctypes.cast(source, ctypes.POINTER(ctypes.c_ubyte)))
    result_blob = _DataBlob()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(source_blob), None, None, None, None, 0x1, ctypes.byref(result_blob),
    ):
        raise OSError("Windows could not protect the GPU sharing credential")
    try:
        protected = ctypes.string_at(result_blob.pbData, result_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(result_blob.pbData)
    return "dpapi:" + base64.urlsafe_b64encode(protected).decode("ascii")


def _unprotect_secret(value: str) -> str:
    if value.startswith("plain:"):
        return value[6:]
    if not value.startswith("dpapi:") or os.name != "nt":
        raise ValueError("The stored GPU sharing credential cannot be decrypted on this account")
    raw = base64.urlsafe_b64decode(value[6:].encode("ascii"))
    source = ctypes.create_string_buffer(raw, len(raw))
    source_blob = _DataBlob(len(raw), ctypes.cast(source, ctypes.POINTER(ctypes.c_ubyte)))
    result_blob = _DataBlob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source_blob), None, None, None, None, 0x1, ctypes.byref(result_blob),
    ):
        raise OSError("Windows could not decrypt the GPU sharing credential")
    try:
        return ctypes.string_at(result_blob.pbData, result_blob.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(result_blob.pbData)


def _clean_hub_url(value: str) -> str:
    parsed = urllib.parse.urlsplit(value.strip().rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(400, "Enter a valid Hub URL without a username or password")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise HTTPException(400, "Enter the Hub base URL only, without a path or query")
    if parsed.scheme != "https":
        host = parsed.hostname.casefold()
        local_host = host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local")
        try:
            local_host = local_host or ipaddress.ip_address(host).is_private
        except ValueError:
            pass
        if not local_host:
            raise HTTPException(400, "Remote Hub URLs must use HTTPS")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


def _request_json(
    url: str, *, method: str = "GET", payload: dict[str, Any] | None = None,
    worker_secret: str | None = None, access_client_id: str | None = None,
    access_client_secret: str | None = None, timeout: float = 12.0,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if worker_secret:
        headers["X-RayVidz-Worker-Token"] = worker_secret
    if access_client_id and access_client_secret:
        headers["CF-Access-Client-Id"] = access_client_id
        headers["CF-Access-Client-Secret"] = access_client_secret
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(16 * 1024 * 1024 + 1)
            if len(body) > 16 * 1024 * 1024:
                raise RuntimeError("The Hub render task manifest exceeds the 16 MB transfer limit")
    except urllib.error.HTTPError as exc:
        detail = exc.read(4096).decode("utf-8", errors="replace")
        try:
            message = json.loads(detail).get("detail", detail)
        except json.JSONDecodeError:
            message = detail
        raise RuntimeError(str(message)[:300] or f"Hub returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach the RayVidz Hub: {exc}") from exc
    try:
        value = json.loads(body.decode("utf-8")) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The Hub returned an invalid response") from exc
    if not isinstance(value, dict):
        raise RuntimeError("The Hub returned an invalid response")
    return value


def _gpu_info() -> tuple[str, int]:
    binary = shutil.which("nvidia-smi")
    if not binary and os.name == "nt":
        candidate = Path(r"C:\Windows\System32\nvidia-smi.exe")
        if candidate.is_file():
            binary = str(candidate)
    if not binary:
        return "No NVIDIA GPU detected", 0
    try:
        result = subprocess.run(
            [binary, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4, check=False,
        )
        if result.returncode == 0:
            rows = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            if rows:
                name, _, memory = rows[0].partition(",")
                return name.strip()[:180] or "NVIDIA GPU", int(memory.strip()) if memory.strip().isdigit() else 0
    except (OSError, subprocess.SubprocessError):
        pass
    return "No NVIDIA GPU detected", 0


def _touch_rate_limit(key: str, *, limit: int = 12, seconds: int = 900) -> None:
    now = time.monotonic()
    recent = [stamp for stamp in _request_windows.get(key, []) if now - stamp < seconds]
    if len(recent) >= limit:
        raise HTTPException(429, "Too many GPU sharing requests. Try again later.")
    recent.append(now)
    _request_windows[key] = recent


def _worker_for_token(token: str | None):
    if not token or len(token) > 128:
        raise HTTPException(401, "A valid worker credential is required")
    main = _main()
    digest = _hash_secret(token)
    with main.SessionLocal() as db:
        worker = db.scalar(select(main.GPUWorker).where(main.GPUWorker.secret_hash == digest))
        if not worker or worker.status not in {"pending", "approved", "rejected", "revoked"}:
            raise HTTPException(401, "This worker is not authorized")
        return worker.id


def _device_json(worker: Any, now: Any, *, busy: bool = False) -> dict[str, Any]:
    last_seen = worker.last_seen
    if last_seen and last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=now.tzinfo)
    online = bool(last_seen and (now - last_seen).total_seconds() <= 75)
    return {
        "id": worker.id, "name": worker.name, "gpu_name": worker.gpu_name,
        "vram_mb": worker.vram_mb, "app_version": worker.app_version,
        "status": worker.status, "available": bool(worker.available and online and worker.status == "approved"),
        "sharing_enabled": bool(worker.available and worker.status == "approved"),
        "busy": busy,
        "online": online, "last_seen": worker.last_seen.isoformat() if worker.last_seen else None,
        "created_at": worker.created_at.isoformat() if worker.created_at else None,
        "approved_at": worker.approved_at.isoformat() if worker.approved_at else None,
    }


@router.post("/admin/invitations")
def create_invitation() -> dict[str, Any]:
    main = _main()
    code = secrets.token_urlsafe(32)
    now = main.utcnow()
    invitation = main.GPUWorkerInvitation(
        code_hash=_hash_secret(code), created_at=now, expires_at=now + timedelta(minutes=30),
    )
    with main.SessionLocal() as db:
        db.add(invitation)
        db.commit()
    return {"code": code, "expires_at": invitation.expires_at.isoformat()}


@router.get("/admin/devices")
def list_devices() -> dict[str, Any]:
    main = _main()
    now = main.utcnow()
    with main.SessionLocal() as db:
        workers = list(db.scalars(select(main.GPUWorker).order_by(main.GPUWorker.created_at.desc())))
        leases = list(db.scalars(select(main.GPUWorkerLease)))
    busy_ids = set()
    for lease in leases:
        lease_until = lease.lease_until
        if lease_until.tzinfo is None:
            lease_until = lease_until.replace(tzinfo=now.tzinfo)
        if lease_until > now:
            busy_ids.add(lease.worker_id)
    return {"devices": [_device_json(worker, now, busy=worker.id in busy_ids) for worker in workers]}


@router.post("/admin/devices/{worker_id}/decision")
def decide_worker(worker_id: str, payload: InvitationDecision) -> dict[str, Any]:
    main = _main()
    with main.SessionLocal() as db:
        worker = db.get(main.GPUWorker, worker_id)
        if not worker:
            raise HTTPException(404, "GPU sharing request was not found")
        if worker.status != "pending":
            raise HTTPException(409, "This GPU sharing request has already been reviewed")
        worker.status = "approved" if payload.decision == "approve" else "rejected"
        worker.available = False
        worker.approved_at = main.utcnow() if payload.decision == "approve" else None
        db.commit()
        db.refresh(worker)
    return {"device": _device_json(worker, main.utcnow())}


@router.delete("/admin/devices/{worker_id}")
def revoke_worker(worker_id: str) -> dict[str, Any]:
    main = _main()
    with main.SessionLocal() as db:
        worker = db.get(main.GPUWorker, worker_id)
        if not worker:
            raise HTTPException(404, "GPU worker was not found")
        leases = list(db.scalars(select(main.GPUWorkerLease).where(main.GPUWorkerLease.worker_id == worker_id)))
        for lease in leases:
            job = db.get(main.Job, lease.job_id)
            if job and job.status == "running":
                job.status = "queued"
                job.progress = 0
                job.message = "Waiting for an approved GPU worker"
            db.delete(lease)
        worker.status = "revoked"
        worker.available = False
        db.commit()
    return {"ok": True}


@router.post("/enroll")
def enroll_worker(payload: EnrollmentRequest, request: Request) -> dict[str, Any]:
    _touch_rate_limit(request.client.host if request.client else "unknown")
    main = _main()
    with main.SessionLocal() as db:
        invitation = db.scalar(select(main.GPUWorkerInvitation).where(
            main.GPUWorkerInvitation.code_hash == _hash_secret(payload.invitation_code),
        ))
        now = main.utcnow()
        expires_at = invitation.expires_at if invitation else None
        if expires_at and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=now.tzinfo)
        if not invitation or invitation.used_at or not expires_at or expires_at <= now:
            raise HTTPException(403, "This Hub invitation is invalid, expired, or already used")
        if db.get(main.GPUWorker, payload.worker_id):
            raise HTTPException(409, "This device has already sent a GPU sharing request")
        invitation.used_at = now
        worker = main.GPUWorker(
            id=payload.worker_id, name=payload.name, gpu_name=payload.gpu_name,
            vram_mb=payload.vram_mb, app_version=payload.app_version, status="pending",
            available=False, secret_hash=_hash_secret(payload.worker_secret), created_at=now,
        )
        db.add(worker)
        db.commit()
    return {"worker_id": payload.worker_id, "status": "pending", "message": "Request sent to the Hub master admin"}


@router.get("/enroll/{worker_id}")
def enrollment_status(worker_id: str, x_rayvidz_worker_token: str | None = Header(default=None)) -> dict[str, Any]:
    authenticated_id = _worker_for_token(x_rayvidz_worker_token)
    if authenticated_id != worker_id:
        raise HTTPException(403, "Worker credentials do not match this request")
    main = _main()
    with main.SessionLocal() as db:
        worker = db.get(main.GPUWorker, worker_id)
        if not worker:
            raise HTTPException(404, "GPU sharing request was not found")
        return {"status": worker.status, "available": bool(worker.available), "approved_at": worker.approved_at.isoformat() if worker.approved_at else None}


@router.post("/worker/heartbeat")
def worker_heartbeat(payload: AvailabilityRequest, x_rayvidz_worker_token: str | None = Header(default=None)) -> dict[str, Any]:
    worker_id = _worker_for_token(x_rayvidz_worker_token)
    main = _main()
    with main.SessionLocal() as db:
        worker = db.get(main.GPUWorker, worker_id)
        if not worker or worker.status != "approved":
            raise HTTPException(403, "The master admin has not approved this worker")
        worker.last_seen = main.utcnow()
        worker.available = payload.available
        lease = db.scalar(select(main.GPUWorkerLease).where(main.GPUWorkerLease.worker_id == worker_id))
        if lease:
            lease.lease_until = main.utcnow() + timedelta(minutes=3)
            lease.updated_at = main.utcnow()
        db.commit()
        return {"ok": True, "available": worker.available}


def _require_lease(db: Any, main: Any, worker_id: str, job_id: str):
    worker = db.get(main.GPUWorker, worker_id)
    if not worker or worker.status != "approved":
        raise HTTPException(403, "The master admin has not approved this worker")
    lease = db.get(main.GPUWorkerLease, job_id)
    if not lease or lease.worker_id != worker_id:
        raise HTTPException(409, "This render task is no longer assigned to this worker")
    job = db.get(main.Job, job_id)
    if not job or job.kind != "production_render":
        raise HTTPException(404, "Production render task was not found")
    return worker, lease, job


def _audio_cues(manifest: Any) -> list[Any]:
    return [*manifest.audio, *(cue for scene in manifest.scenes for shot in scene.shots for cue in shot.audio)]


@router.post("/worker/claim")
def claim_render_job(x_rayvidz_worker_token: str | None = Header(default=None)) -> dict[str, Any]:
    worker_id = _worker_for_token(x_rayvidz_worker_token)
    main = _main()
    now = main.utcnow()
    claimed: tuple[str, str] | None = None
    with _claim_lock:
        with main.SessionLocal() as db:
            worker = db.get(main.GPUWorker, worker_id)
            if not worker or worker.status != "approved" or not worker.available:
                return {}
            worker.last_seen = now
            leases = list(db.scalars(select(main.GPUWorkerLease)))
            for old_lease in leases:
                lease_until = old_lease.lease_until
                if lease_until.tzinfo is None:
                    lease_until = lease_until.replace(tzinfo=now.tzinfo)
                if lease_until <= now:
                    old_job = db.get(main.Job, old_lease.job_id)
                    if old_job and old_job.status == "running":
                        old_job.status = "queued"
                        old_job.progress = 0
                        old_job.message = "GPU worker disconnected; render returned to the queue"
                    db.delete(old_lease)
            active = db.scalar(select(main.GPUWorkerLease).where(main.GPUWorkerLease.worker_id == worker_id))
            if active:
                db.commit()
                return {}
            jobs = list(db.scalars(
                select(main.Job).where(
                    main.Job.kind == "production_render", main.Job.status == "queued",
                    main.Job.cancel_requested.is_(False),
                ).order_by(main.Job.created_at.asc()).limit(20)
            ))
            for job in jobs:
                if db.get(main.GPUWorkerLease, job.id):
                    continue
                db.add(main.GPUWorkerLease(
                    job_id=job.id, worker_id=worker_id,
                    lease_until=now + timedelta(minutes=3), started_at=now, updated_at=now,
                ))
                job.status = "running"
                job.progress = 1
                job.message = f"Accepted by GPU worker: {worker.name}"
                job.updated_at = now
                claimed = (job.id, job.project_id)
                break
            db.commit()
    if not claimed:
        return {}

    job_id, project_id = claimed
    from backend.production.service import _render_manifest_for_job
    from backend.production.storage import project_production_dir
    try:
        manifest, preview_seconds = _render_manifest_for_job(main, project_id, job_id)
        if manifest is None:
            raise RuntimeError("Production manifest is missing")
        audio_ids = {cue.asset_id for cue in _audio_cues(manifest) if cue.asset_id}
        audio_assets = []
        with main.SessionLocal() as db:
            for asset_id in sorted(audio_ids):
                asset = db.get(main.Asset, asset_id)
                if not asset or asset.project_id != project_id or asset.media_type != "audio":
                    raise RuntimeError(f"Audio asset {asset_id!r} is not available for this render")
                path = (main.DATA_DIR / asset.stored_name).resolve()
                if main.DATA_DIR.resolve() not in path.parents or not path.is_file():
                    raise RuntimeError(f"Audio asset {asset_id!r} is missing from the Hub")
                suffix = Path(asset.stored_name).suffix.lower()
                if suffix not in {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus"}:
                    suffix = ".bin"
                audio_assets.append({"id": asset.id, "suffix": suffix})
        with main.SessionLocal() as db:
            job = db.get(main.Job, job_id)
            lease = db.get(main.GPUWorkerLease, job_id)
            if not job or not lease or lease.worker_id != worker_id:
                raise RuntimeError("The Hub could not keep the worker render assignment")
            return {
                "job_id": job_id, "project_id": project_id,
                "manifest": manifest.model_dump(mode="json"), "preview_seconds": preview_seconds,
                "audio_assets": audio_assets,
            }
    except Exception as exc:
        with main.SessionLocal() as db:
            job = db.get(main.Job, job_id)
            if job:
                job.status = "failed"
                job.error = str(exc)[:3000]
                job.message = "GPU worker could not prepare render task"
            lease = db.get(main.GPUWorkerLease, job_id)
            if lease:
                db.delete(lease)
            db.commit()
        raise HTTPException(500, f"Could not prepare GPU render task: {str(exc)[:300]}") from exc


@router.get("/worker/jobs/{job_id}/assets/{asset_id}")
def download_worker_asset(job_id: str, asset_id: str, x_rayvidz_worker_token: str | None = Header(default=None)):
    worker_id = _worker_for_token(x_rayvidz_worker_token)
    main = _main()
    with main.SessionLocal() as db:
        _worker, _lease, job = _require_lease(db, main, worker_id, job_id)
        asset = db.get(main.Asset, asset_id)
        if not asset or asset.project_id != job.project_id or asset.media_type != "audio":
            raise HTTPException(404, "Render input asset was not found")
        path = (main.DATA_DIR / asset.stored_name).resolve()
        if main.DATA_DIR.resolve() not in path.parents or not path.is_file():
            raise HTTPException(404, "Render input asset file is missing")
        return FileResponse(path, media_type=asset.mime_type, filename=path.name)


@router.post("/worker/jobs/{job_id}/progress")
def update_worker_progress(job_id: str, payload: WorkerProgress, x_rayvidz_worker_token: str | None = Header(default=None)) -> dict[str, Any]:
    worker_id = _worker_for_token(x_rayvidz_worker_token)
    main = _main()
    now = main.utcnow()
    with main.SessionLocal() as db:
        worker, lease, job = _require_lease(db, main, worker_id, job_id)
        if job.cancel_requested:
            job.status = "cancelled"
            job.message = "Render cancelled"
            db.delete(lease)
            db.commit()
            raise HTTPException(409, "This render was cancelled by the Hub")
        job.progress = max(1, min(97, payload.progress))
        job.message = payload.message
        job.updated_at = now
        worker.last_seen = now
        lease.lease_until = now + timedelta(minutes=3)
        lease.updated_at = now
        db.commit()
    return {"ok": True}


@router.post("/worker/jobs/{job_id}/fail")
def fail_worker_job(job_id: str, payload: WorkerFailure, x_rayvidz_worker_token: str | None = Header(default=None)) -> dict[str, Any]:
    worker_id = _worker_for_token(x_rayvidz_worker_token)
    main = _main()
    with main.SessionLocal() as db:
        _worker, lease, job = _require_lease(db, main, worker_id, job_id)
        if job.cancel_requested:
            job.status = "cancelled"
            job.message = "Render cancelled"
        else:
            job.status = "failed"
            job.error = payload.error
            job.message = "GPU worker render failed"
        job.updated_at = main.utcnow()
        db.delete(lease)
        db.commit()
    return {"ok": True}


@router.post("/worker/jobs/{job_id}/complete")
def complete_worker_job(
    job_id: str, video: UploadFile = File(...), report_json: str = Form(...),
    x_rayvidz_worker_token: str | None = Header(default=None),
) -> dict[str, Any]:
    worker_id = _worker_for_token(x_rayvidz_worker_token)
    main = _main()
    if len(report_json) > 100_000:
        raise HTTPException(413, "Worker report is too large")
    try:
        worker_report = json.loads(report_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "Worker report is not valid JSON") from exc
    if not isinstance(worker_report, dict):
        raise HTTPException(400, "Worker report must be a JSON object")
    with main.SessionLocal() as db:
        _worker, _lease, job = _require_lease(db, main, worker_id, job_id)
        project_id = job.project_id
        if job.cancel_requested:
            job.status = "cancelled"
            job.message = "Render cancelled"
            db.delete(_lease)
            db.commit()
            raise HTTPException(409, "This render was cancelled by the Hub")

    incoming_dir = main.TEMP_DIR / "gpu-worker-results"
    incoming_dir.mkdir(parents=True, exist_ok=True)
    temp_path = incoming_dir / f"{job_id}-{uuid.uuid4().hex}.upload"
    size = 0
    try:
        with temp_path.open("wb") as stream:
            while chunk := video.file.read(1024 * 1024):
                size += len(chunk)
                if size > 4_000_000_000:
                    raise HTTPException(413, "Worker MP4 exceeds the 4 GB upload limit")
                stream.write(chunk)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    if size < 1024:
        temp_path.unlink(missing_ok=True)
        raise HTTPException(422, "Worker returned an empty or incomplete MP4")

    from backend.production.service import _render_manifest_for_job
    from backend.production.quality import write_report, validate_mp4
    from backend.production.storage import project_production_dir
    try:
        manifest, preview_seconds = _render_manifest_for_job(main, project_id, job_id)
        if manifest is None:
            raise RuntimeError("Project production manifest disappeared before worker completion")
        duration = max(scene.start + scene.duration for scene in manifest.scenes)
        if preview_seconds is not None:
            duration = min(duration, float(preview_seconds))
        expected_frames = max(1, round(duration * manifest.output.fps))
        expected_duration = expected_frames / manifest.output.fps
        cues = _audio_cues(manifest)
        audio_mix = worker_report.get("audio_mix")
        if isinstance(audio_mix, dict) and isinstance(audio_mix.get("audio_cues"), list):
            expected_audio = any(item.get("status") == "mixed" for item in audio_mix["audio_cues"] if isinstance(item, dict))
        else:
            expected_audio = None
        validation = validate_mp4(
            temp_path, expected_width=manifest.output.width, expected_height=manifest.output.height,
            expected_fps=manifest.output.fps, expected_frames=expected_frames,
            expected_duration=expected_duration, expected_video_codec="h264", expected_audio=expected_audio,
        )
        if not validation["ok"]:
            raise RuntimeError("Hub rejected the worker MP4: " + "; ".join(validation["issues"]))
        safe_name = re.sub(r"[^A-Za-z0-9-]+", "-", manifest.name).strip("-")[:70] or "production"
        preview_label = f"-Preview-{preview_seconds}s" if preview_seconds is not None else ""
        output_name = f"{safe_name}{preview_label}-{job_id[:8]}.mp4"
        output_path = main.EXPORT_DIR / output_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.replace(output_path)
        validation["path"] = str(output_path)
        validation.update({"worker_id": worker_id, "remote_execution": True, "worker_report": worker_report})
        write_report(project_production_dir(main.DATA_DIR, project_id) / "reports" / f"{job_id}.json", validation)
        with main.SessionLocal() as db:
            worker, lease, job = _require_lease(db, main, worker_id, job_id)
            if job.cancel_requested:
                output_path.unlink(missing_ok=True)
                job.status = "cancelled"
                job.message = "Render cancelled"
            else:
                job.status = "completed"
                job.progress = 100
                job.message = f"Render completed by {worker.name}"
                job.output_name = output_name
                job.error = None
            job.updated_at = main.utcnow()
            worker.last_seen = main.utcnow()
            db.delete(lease)
            db.commit()
        if job.cancel_requested:
            raise HTTPException(409, "This render was cancelled by the Hub")
        return {"ok": True, "output_name": output_name, "validation": validation}
    except HTTPException:
        temp_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        temp_path.unlink(missing_ok=True)
        if "output_path" in locals() and output_path.is_file() and main.EXPORT_DIR.resolve() in output_path.resolve().parents:
            output_path.unlink(missing_ok=True)
        with main.SessionLocal() as db:
            _worker, lease, job = _require_lease(db, main, worker_id, job_id)
            job.status = "failed"
            job.error = str(exc)[:3000]
            job.message = "Hub validation of GPU worker output failed"
            db.delete(lease)
            db.commit()
        raise HTTPException(422, str(exc)[:500]) from exc


@router.get("/local")
def local_status() -> dict[str, Any]:
    config = _read_config()
    gpu_name, vram_mb = _gpu_info()
    return {
        "device_name": platform.node() or socket.gethostname(), "gpu_name": gpu_name, "vram_mb": vram_mb,
        "connected": bool(config.get("hub_url") and config.get("worker_id")),
        "hub_url": config.get("hub_url"), "worker_id": config.get("worker_id"),
        "status": config.get("status", "disconnected"), "available": bool(config.get("available", False)),
        "last_error": config.get("last_error"),
    }


@router.post("/local/connect")
def local_connect(payload: LocalConnectRequest) -> dict[str, Any]:
    hub_url = _clean_hub_url(payload.hub_url)
    if bool(payload.access_client_id) != bool(payload.access_client_secret):
        raise HTTPException(422, "Enter both Cloudflare Access service-token fields, or leave both blank")
    gpu_name, vram_mb = _gpu_info()
    if gpu_name == "No NVIDIA GPU detected":
        raise HTTPException(409, "No NVIDIA GPU was detected on this PC. Install or update the NVIDIA driver before sharing its GPU.")
    worker_id = uuid.uuid4().hex
    worker_secret = secrets.token_urlsafe(48)
    request_body = {
        "invitation_code": payload.invitation_code, "worker_id": worker_id,
        "worker_secret": worker_secret, "name": payload.name,
        "gpu_name": gpu_name, "vram_mb": vram_mb, "app_version": "0.1.0",
    }
    try:
        response = _request_json(
            f"{hub_url}/api/workers/enroll", method="POST", payload=request_body,
            access_client_id=payload.access_client_id or None,
            access_client_secret=payload.access_client_secret or None,
        )
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    config = {
        "hub_url": hub_url, "worker_id": worker_id, "worker_secret": worker_secret,
        "access_client_id": payload.access_client_id, "access_client_secret": payload.access_client_secret,
        "status": response.get("status", "pending"), "available": False,
    }
    _write_config(config)
    return {"connected": True, "worker_id": worker_id, "status": config["status"], "gpu_name": gpu_name, "vram_mb": vram_mb}


@router.patch("/local/availability")
def local_availability(payload: AvailabilityRequest) -> dict[str, Any]:
    config = _read_config()
    if not config.get("hub_url") or not config.get("worker_secret"):
        raise HTTPException(409, "Connect this PC to a Hub first")
    if payload.available and config.get("status") != "approved":
        raise HTTPException(409, "The Hub master admin must approve this PC before GPU sharing can be enabled")
    config["available"] = payload.available
    _write_config(config)
    return {"available": payload.available}


@router.post("/local/disconnect")
def local_disconnect() -> dict[str, Any]:
    config = _read_config()
    if config.get("hub_url") and config.get("worker_secret") and config.get("worker_id"):
        try:
            _request_json(
                f"{config['hub_url']}/api/workers/worker/heartbeat", method="POST",
                payload={"available": False}, worker_secret=config["worker_secret"],
                access_client_id=config.get("access_client_id"),
                access_client_secret=config.get("access_client_secret"), timeout=4,
            )
        except RuntimeError:
            pass
    _config_path().unlink(missing_ok=True)
    return {"ok": True}


def _worker_url(config: dict[str, Any], path: str) -> str:
    return f"{config['hub_url']}/api/workers/worker{path}"


def _download_task_asset(config: dict[str, Any], job_id: str, asset: dict[str, Any], destination: Path) -> Path:
    asset_id = str(asset.get("id", ""))
    suffix = str(asset.get("suffix", ".bin"))
    if not re.fullmatch(r"[a-f0-9]{32}", asset_id) or suffix not in {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus", ".bin"}:
        raise RuntimeError("Hub sent invalid render asset metadata")
    parsed = urllib.parse.urlsplit(_worker_url(config, f"/jobs/{job_id}/assets/{asset_id}"))
    connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(parsed.hostname, parsed.port, timeout=120)
    headers = {"X-RayVidz-Worker-Token": str(config["worker_secret"]), "Accept": "application/octet-stream"}
    if config.get("access_client_id") and config.get("access_client_secret"):
        headers["CF-Access-Client-Id"] = str(config["access_client_id"])
        headers["CF-Access-Client-Secret"] = str(config["access_client_secret"])
    try:
        connection.request("GET", parsed.path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            details = response.read(4096).decode("utf-8", errors="replace")
            raise RuntimeError(f"Could not download render input ({response.status}): {details[:250]}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as stream:
            shutil.copyfileobj(response, stream, length=1024 * 1024)
    finally:
        connection.close()
    if not destination.is_file() or destination.stat().st_size == 0:
        raise RuntimeError("Hub returned an empty render input asset")
    return destination


def _upload_task_result(config: dict[str, Any], job_id: str, video_path: Path, report: dict[str, Any]) -> dict[str, Any]:
    parsed = urllib.parse.urlsplit(_worker_url(config, f"/jobs/{job_id}/complete"))
    connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(parsed.hostname, parsed.port, timeout=600)
    boundary = "rayvidz-" + secrets.token_hex(24)
    report_body = json.dumps(report, ensure_ascii=False).encode("utf-8")
    prefix = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"report_json\"\r\n"
        "Content-Type: application/json; charset=utf-8\r\n\r\n"
    ).encode("ascii") + report_body + b"\r\n" + (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"{job_id}.mp4\"\r\n"
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("ascii")
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    headers = {
        "X-RayVidz-Worker-Token": str(config["worker_secret"]),
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(prefix) + video_path.stat().st_size + len(suffix)),
        "Accept": "application/json",
    }
    if config.get("access_client_id") and config.get("access_client_secret"):
        headers["CF-Access-Client-Id"] = str(config["access_client_id"])
        headers["CF-Access-Client-Secret"] = str(config["access_client_secret"])
    try:
        connection.putrequest("POST", parsed.path)
        for key, value in headers.items():
            connection.putheader(key, value)
        connection.endheaders()
        connection.send(prefix)
        with video_path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                connection.send(chunk)
        connection.send(suffix)
        response = connection.getresponse()
        body = response.read(512 * 1024)
        if response.status < 200 or response.status >= 300:
            try:
                message = json.loads(body.decode("utf-8")).get("detail", body.decode("utf-8", errors="replace"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                message = body.decode("utf-8", errors="replace")
            raise RuntimeError(str(message)[:500] or f"Hub rejected the completed render ({response.status})")
        try:
            result = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Hub returned an invalid render completion response") from exc
        return result if isinstance(result, dict) else {}
    finally:
        connection.close()


def _post_task_progress(config: dict[str, Any], job_id: str, progress: int, message: str) -> None:
    _request_json(
        _worker_url(config, f"/jobs/{job_id}/progress"), method="POST",
        payload={"progress": max(0, min(100, progress)), "message": message[:255]},
        worker_secret=config["worker_secret"], access_client_id=config.get("access_client_id"),
        access_client_secret=config.get("access_client_secret"), timeout=20,
    )


def _keep_worker_alive(config: dict[str, Any], done: threading.Event) -> None:
    while not done.wait(18):
        current = _read_config()
        try:
            _request_json(
                _worker_url(config, "/heartbeat"), method="POST",
                payload={"available": bool(current.get("available", True))},
                worker_secret=config["worker_secret"], access_client_id=config.get("access_client_id"),
                access_client_secret=config.get("access_client_secret"), timeout=12,
            )
        except RuntimeError:
            continue


def _run_claimed_task(config: dict[str, Any], task: dict[str, Any]) -> None:
    main = _main()
    job_id = str(task.get("job_id", ""))
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise RuntimeError("Hub returned an invalid render job identifier")
    worker_root = (main.DATA_DIR / "worker-tasks").resolve()
    worker_root.mkdir(parents=True, exist_ok=True)
    workspace = (worker_root / job_id).resolve()
    if worker_root not in workspace.parents:
        raise RuntimeError("Worker task directory escaped its workspace")
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    heartbeat_done = threading.Event()
    heartbeat = threading.Thread(target=_keep_worker_alive, args=(config, heartbeat_done), name=f"rayvidz-worker-heartbeat-{job_id[:8]}", daemon=True)
    heartbeat.start()
    try:
        audio_assets: dict[str, Path] = {}
        for asset in task.get("audio_assets", []):
            asset_id = str(asset.get("id", ""))
            suffix = str(asset.get("suffix", ".bin"))
            asset_path = workspace / "inputs" / f"{asset_id}{suffix}"
            _download_task_asset(config, job_id, asset, asset_path)
            audio_assets[asset_id] = asset_path
        from backend.production.remote_worker import execute_remote_render

        last_update = [0.0]

        def progress(percent: int, message: str) -> None:
            now = time.monotonic()
            if percent >= 94 or now - last_update[0] >= 2.0:
                _post_task_progress(config, job_id, percent, message)
                last_update[0] = now

        output_path, report = execute_remote_render(task, workspace, audio_assets, progress)
        progress(97, "Uploading the rendered MP4 to the Hub")
        report.pop("path", None)
        _upload_task_result(config, job_id, output_path, report)
        config["last_error"] = None
    except Exception as exc:
        try:
            _request_json(
                _worker_url(config, f"/jobs/{job_id}/fail"), method="POST",
                payload={"error": str(exc)[:3000]}, worker_secret=config["worker_secret"],
                access_client_id=config.get("access_client_id"),
                access_client_secret=config.get("access_client_secret"), timeout=15,
            )
        except RuntimeError:
            pass
        config["last_error"] = str(exc)[:300]
    finally:
        heartbeat_done.set()
        heartbeat.join(timeout=2)
        try:
            if workspace.is_dir() and worker_root in workspace.parents:
                shutil.rmtree(workspace)
        except OSError:
            pass
        try:
            _write_config(config)
        except OSError:
            pass


def worker_sharing_loop(stop_event: Any) -> None:
    while not stop_event.is_set():
        config = _read_config()
        if config.get("hub_url") and config.get("worker_id") and config.get("worker_secret"):
            try:
                status = _request_json(
                    f"{config['hub_url']}/api/workers/enroll/{config['worker_id']}",
                    worker_secret=config["worker_secret"],
                    access_client_id=config.get("access_client_id"),
                    access_client_secret=config.get("access_client_secret"), timeout=8,
                )
                config["status"] = status.get("status", config.get("status", "pending"))
                config["last_error"] = None
                if config["status"] == "approved":
                    _request_json(
                        f"{config['hub_url']}/api/workers/worker/heartbeat", method="POST",
                        payload={"available": bool(config.get("available", False))},
                        worker_secret=config["worker_secret"],
                        access_client_id=config.get("access_client_id"),
                        access_client_secret=config.get("access_client_secret"), timeout=8,
                    )
                    if config.get("available"):
                        task = _request_json(
                            _worker_url(config, "/claim"), method="POST", payload={},
                            worker_secret=config["worker_secret"],
                            access_client_id=config.get("access_client_id"),
                            access_client_secret=config.get("access_client_secret"), timeout=30,
                        )
                        if task.get("job_id"):
                            _run_claimed_task(config, task)
                elif config["status"] in {"rejected", "revoked"}:
                    config["available"] = False
            except RuntimeError as exc:
                config["last_error"] = str(exc)[:300]
            try:
                _write_config(config)
            except OSError:
                pass
        stop_event.wait(15)
