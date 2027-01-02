import json
from pathlib import Path
from urllib.error import URLError

import pytest

from app import tasks


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


def test_chatterbox_client_posts_turkish_reference_and_saves_wav(tmp_path: Path, monkeypatch):
    reference = tmp_path / "speaker.wav"
    reference.write_bytes(b"reference")
    target = tmp_path / "clips" / "line.wav"
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse(b"RIFF" + b"\x00" * 64)

    monkeypatch.setattr(tasks.settings, "chatterbox_url", "http://chatterbox:8010")
    monkeypatch.setattr(tasks.settings, "chatterbox_exaggeration", 0.7)
    monkeypatch.setattr(tasks.settings, "chatterbox_cfg_weight", 0.4)
    monkeypatch.setattr(tasks.urllib.request, "urlopen", fake_urlopen)

    tasks._synthesize_chatterbox("Merhaba dünya.", reference, target)

    assert captured["url"] == "http://chatterbox:8010/synthesize"
    assert captured["timeout"] == 900
    assert captured["payload"] == {
        "text": "Merhaba dünya.",
        "language_id": "tr",
        "audio_prompt_path": str(reference),
        "exaggeration": 0.7,
        "cfg_weight": 0.4,
    }
    assert target.read_bytes().startswith(b"RIFF")


def test_chatterbox_client_reports_unavailable_service(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(tasks.settings, "chatterbox_url", "http://not-running:8010")

    def fail_urlopen(*_args, **_kwargs):
        raise URLError("connection refused")

    monkeypatch.setattr(tasks.urllib.request, "urlopen", fail_urlopen)

    with pytest.raises(RuntimeError, match="Chatterbox service is unavailable"):
        tasks._synthesize_chatterbox("Merhaba.", tmp_path / "speaker.wav", tmp_path / "line.wav")
