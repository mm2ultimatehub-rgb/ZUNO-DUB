from datetime import datetime, timezone
from typing import Generator

from sqlmodel import Field, Session, SQLModel, create_engine

from .config import settings


class Project(SQLModel, table=True):
    id: str = Field(primary_key=True)
    filename: str
    source_path: str
    output_path: str | None = None
    source_language: str = "en"
    target_language: str = "tr"
    status: str = "uploaded"
    stage: str = "Upload complete"
    progress: int = 0
    duration_seconds: float | None = None
    error_message: str | None = None
    consent_confirmed: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Segment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: str = Field(foreign_key="project.id", index=True)
    start: float
    end: float
    speaker_id: str = "speaker_1"
    original_text: str
    translated_text: str = ""
    confidence: float | None = None


engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
    pool_pre_ping=True,
)


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
