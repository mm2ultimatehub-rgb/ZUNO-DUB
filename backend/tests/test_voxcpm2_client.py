import sys
from pathlib import Path
from types import SimpleNamespace

from app import tasks


def test_voxcpm2_synthesizer_uses_reference_voice_and_writes_wav(tmp_path: Path, monkeypatch):
    reference = tmp_path / "speaker.wav"
    reference.write_bytes(b"reference")
    target = tmp_path / "clips" / "line.wav"
    captured = {}

    class FakeSynthesizer:
        tts_model = SimpleNamespace(sample_rate=48000)

        def generate(self, **kwargs):
            captured["generate"] = kwargs
            return [0.0, 0.2, -0.2]

    def fake_write(path, waveform, sample_rate, subtype):
        captured["write"] = {
            "path": path,
            "waveform": waveform,
            "sample_rate": sample_rate,
            "subtype": subtype,
        }

    monkeypatch.setitem(sys.modules, "soundfile", SimpleNamespace(write=fake_write))
    monkeypatch.setattr(tasks.settings, "voxcpm_cfg_value", 99.0)
    monkeypatch.setattr(tasks.settings, "voxcpm_inference_timesteps", 0)

    tasks._synthesize_voxcpm2(FakeSynthesizer(), "Merhaba dünya.", reference, target)

    assert captured["generate"] == {
        "text": "Merhaba dünya.",
        "reference_wav_path": str(reference),
        "cfg_value": 5.0,
        "inference_timesteps": 1,
    }
    assert captured["write"] == {
        "path": str(target),
        "waveform": [0.0, 0.2, -0.2],
        "sample_rate": 48000,
        "subtype": "PCM_16",
    }


def test_voxcpm2_synthesizer_falls_back_to_48khz_when_model_has_no_rate(tmp_path: Path, monkeypatch):
    reference = tmp_path / "speaker.wav"
    reference.write_bytes(b"reference")
    target = tmp_path / "line.wav"
    captured = {}

    class FakeSynthesizer:
        tts_model = SimpleNamespace()

        def generate(self, **_kwargs):
            return [0.0, 0.1]

    def fake_write(path, _waveform, sample_rate, subtype):
        captured.update(path=path, sample_rate=sample_rate, subtype=subtype)

    monkeypatch.setitem(sys.modules, "soundfile", SimpleNamespace(write=fake_write))
    monkeypatch.setattr(tasks.settings, "voxcpm_cfg_value", 2.0)
    monkeypatch.setattr(tasks.settings, "voxcpm_inference_timesteps", 10)

    tasks._synthesize_voxcpm2(FakeSynthesizer(), "Merhaba.", reference, target)

    assert captured == {"path": str(target), "sample_rate": 48000, "subtype": "PCM_16"}
