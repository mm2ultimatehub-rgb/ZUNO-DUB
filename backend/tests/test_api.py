from fastapi.testclient import TestClient

from app.main import app


def test_upload_requires_voice_and_media_rights_confirmation():
    with TestClient(app) as client:
        response = client.post(
            "/api/projects",
            files={"file": ("sample.mp4", b"not really a video", "video/mp4")},
            data={"consent_confirmed": "false"},
        )
    assert response.status_code == 400
    assert "rights or permission" in response.json()["detail"]


def test_upload_rejects_unsupported_file_types():
    with TestClient(app) as client:
        response = client.post(
            "/api/projects",
            files={"file": ("notes.txt", b"plain text", "text/plain")},
            data={"consent_confirmed": "true"},
        )
    assert response.status_code == 415
    assert "Supported video formats" in response.json()["detail"]
