import uuid
import shutil
import json
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from .config import settings
from .db import Project, Segment, create_db_and_tables, get_session
from .media import MediaError, probe_media
from .queue import get_queue, get_redis

SessionDep = Annotated[Session, Depends(get_session)]

ALLOWED_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}


class SegmentEdit(BaseModel):
    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, gt=0)
    speaker_id: str | None = Field(default=None, min_length=1, max_length=80)
    original_text: str | None = Field(default=None, max_length=5000)
    translated_text: str | None = Field(default=None, max_length=5000)


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_db_and_tables()
    yield


app = FastAPI(
    title="ZUNO DUB API",
    version="0.1.0",
    description="Self-hosted AI video dubbing pipeline API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    redis_ok = False
    try:
        redis_ok = bool(get_redis().ping())
    except Exception:
        pass
    chatterbox_ready = False
    if settings.tts_provider.lower() == "chatterbox":
        try:
            with urllib.request.urlopen(settings.chatterbox_url.rstrip("/") + "/health", timeout=1.5) as response:
                chatterbox_ready = bool(json.loads(response.read().decode("utf-8")).get("ready"))
        except (urllib.error.URLError, TimeoutError, ValueError):
            chatterbox_ready = False
    return {
        "ok": True,
        "service": "zuno-dub-api",
        "redis": redis_ok,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "diarization": bool(settings.enable_diarization and settings.hf_token),
        "demucs": bool(settings.enable_demucs),
        "xtts_terms_accepted": bool(settings.coqui_tos_agreed),
        "tts_provider": settings.tts_provider.lower(),
        "chatterbox_ready": chatterbox_ready,
        "ai_models": "loaded by worker when required",
    }


@app.post("/api/projects", response_model=Project, status_code=201)
async def create_project(
    session: SessionDep,
    file: Annotated[UploadFile, File(...)],
    consent_confirmed: Annotated[bool, Form(...)],
    source_language: Annotated[str, Form()] = settings.source_language,
    target_language: Annotated[str, Form()] = settings.target_language,
) -> Project:
    if source_language.lower() != "en" or target_language.lower() != "tr":
        raise HTTPException(status_code=422, detail="This release supports English to Turkish dubbing only.")
    if not consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Confirm that you have the rights or permission to process and clone the speakers' voices.",
        )

    extension = Path(file.filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Supported video formats: MP4, MKV, MOV, WEBM, AVI.")

    project_id = str(uuid.uuid4())
    safe_name = f"{project_id}{extension}"
    destination = settings.data_dir / "uploads" / safe_name
    max_bytes = settings.max_upload_mb * 1024 * 1024
    written = 0

    try:
        with destination.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Upload exceeds the {settings.max_upload_mb} MB limit.",
                    )
                target.write(chunk)
        if written == 0:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")
        info = probe_media(destination)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except MediaError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    project = Project(
        id=project_id,
        filename=Path(file.filename or safe_name).name,
        source_path=str(destination),
        source_language=source_language[:12],
        target_language=target_language[:12],
        status="uploaded",
        stage="Video uploaded. Ready to analyze.",
        progress=0,
        duration_seconds=float(info["duration"]),
        consent_confirmed=True,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


@app.get("/api/projects", response_model=list[Project])
def list_projects(session: SessionDep) -> list[Project]:
    return session.exec(select(Project).order_by(Project.created_at.desc())).all()


@app.get("/api/projects/{project_id}", response_model=Project)
def get_project(project_id: str, session: SessionDep) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


@app.post("/api/projects/{project_id}/analyze", response_model=Project)
def analyze_project(project_id: str, session: SessionDep) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project.status in {"queued", "processing", "rendering"}:
        raise HTTPException(status_code=409, detail="This project is already processing.")
    project.status = "queued"
    project.stage = "Waiting for the AI worker."
    project.progress = 1
    project.error_message = None
    project.updated_at = datetime.now(timezone.utc)
    session.add(project)
    session.commit()
    try:
        get_queue().enqueue(
            "app.tasks.analyze_project",
            project_id,
            job_timeout=settings.rq_job_timeout_seconds,
            result_ttl=86400,
        )
    except Exception as exc:
        project.status = "failed"
        project.stage = "Could not queue analysis"
        project.error_message = str(exc)
        session.add(project)
        session.commit()
        session.refresh(project)
        raise HTTPException(status_code=503, detail=f"Could not reach the Redis worker queue: {exc}") from exc
    session.refresh(project)
    return project


@app.get("/api/projects/{project_id}/segments", response_model=list[Segment])
def get_segments(project_id: str, session: SessionDep) -> list[Segment]:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return session.exec(
        select(Segment).where(Segment.project_id == project_id).order_by(Segment.start)
    ).all()


@app.patch("/api/projects/{project_id}/segments/{segment_id}", response_model=Segment)
def edit_segment(
    project_id: str,
    segment_id: int,
    changes: SegmentEdit,
    session: SessionDep,
) -> Segment:
    segment = session.get(Segment, segment_id)
    if segment is None or segment.project_id != project_id:
        raise HTTPException(status_code=404, detail="Transcript segment not found.")
    updates = changes.model_dump(exclude_unset=True)
    new_start = updates.get("start", segment.start)
    new_end = updates.get("end", segment.end)
    if new_end <= new_start:
        raise HTTPException(status_code=422, detail="Segment end must be later than its start.")
    for key, value in updates.items():
        setattr(segment, key, value)
    session.add(segment)
    session.commit()
    session.refresh(segment)
    return segment


@app.post("/api/projects/{project_id}/dub", response_model=Project)
def render_dub(project_id: str, session: SessionDep) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project.status in {"processing", "rendering", "queued"}:
        raise HTTPException(status_code=409, detail="Wait for the current job to finish.")
    segment = session.exec(
        select(Segment).where(
            Segment.project_id == project_id,
            Segment.translated_text != "",
        ).limit(1)
    ).first()
    if segment is None:
        raise HTTPException(status_code=409, detail="Analyze the video and review its Turkish translations first.")

    project.status = "queued"
    project.stage = "Waiting to render the Turkish dub."
    project.progress = 1
    project.error_message = None
    project.updated_at = datetime.now(timezone.utc)
    session.add(project)
    session.commit()
    try:
        get_queue().enqueue(
            "app.tasks.dub_project",
            project_id,
            job_timeout=settings.rq_job_timeout_seconds,
            result_ttl=86400,
        )
    except Exception as exc:
        project.status = "failed"
        project.stage = "Could not queue dubbing"
        project.error_message = str(exc)
        session.add(project)
        session.commit()
        session.refresh(project)
        raise HTTPException(status_code=503, detail=f"Could not reach the Redis worker queue: {exc}") from exc
    session.refresh(project)
    return project


@app.get("/api/projects/{project_id}/download")
def download_dub(project_id: str, session: SessionDep) -> FileResponse:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not project.output_path or not Path(project.output_path).is_file():
        raise HTTPException(status_code=404, detail="The dubbed MP4 is not ready yet.")
    return FileResponse(
        project.output_path,
        media_type="video/mp4",
        filename=f"{Path(project.filename).stem}-tr-dub.mp4",
    )
