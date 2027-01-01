from datetime import datetime, timezone

from app.db import Project, Segment


def test_project_defaults_are_ready_for_upload():
    project = Project(
        id="test-project",
        filename="sample.mp4",
        source_path="/tmp/sample.mp4",
        consent_confirmed=True,
    )

    assert project.status == "uploaded"
    assert project.target_language == "tr"
    assert isinstance(project.created_at, datetime)


def test_segment_keeps_speaker_and_timing():
    segment = Segment(
        project_id="test-project",
        start=1.25,
        end=3.75,
        speaker_id="speaker_2",
        original_text="Hello there.",
        translated_text="Merhaba.",
    )

    assert segment.end > segment.start
    assert segment.speaker_id == "speaker_2"
    assert segment.translated_text == "Merhaba."
