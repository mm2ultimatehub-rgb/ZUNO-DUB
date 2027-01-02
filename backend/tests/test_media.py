from pathlib import Path
import shutil

import pytest

from app.media import (
    MediaError,
    extract_audio,
    fit_speech_to_slot,
    mux_dubbed_video,
    probe_audio_duration,
    probe_media,
    run,
)


def test_probe_reports_missing_ffprobe_input_as_media_error():
    with pytest.raises(MediaError):
        probe_media(Path("/definitely/not/a/real/video.mp4"))


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="FFmpeg/ffprobe is not installed",
)
def test_fit_speech_to_slot_speeds_up_without_truncating(tmp_path: Path):
    speech = tmp_path / "long-speech.wav"
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=660:duration=2.0",
        "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(speech),
    ])

    fitted, factor, still_overflows = fit_speech_to_slot(speech, 1.5, max_speed=1.2)

    assert fitted.is_file()
    assert factor == pytest.approx(1.2)
    assert still_overflows is True
    assert probe_audio_duration(fitted) < probe_audio_duration(speech)
    assert probe_audio_duration(fitted) > 1.5


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="FFmpeg/ffprobe is not installed",
)
def test_fit_speech_to_slot_leaves_short_line_untouched(tmp_path: Path):
    speech = tmp_path / "short-speech.wav"
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=660:duration=0.5",
        "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(speech),
    ])

    fitted, factor, still_overflows = fit_speech_to_slot(speech, 1.0)

    assert fitted == speech
    assert factor == 1.0
    assert still_overflows is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed")
def test_extract_and_mux_creates_playable_mp4(tmp_path: Path):
    source = tmp_path / "source.mp4"
    background = tmp_path / "background.wav"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "dubbed.mp4"

    run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=black:s=160x90:d=2:r=24",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(source),
    ])
    info = probe_media(source)
    assert 1.9 <= info["duration"] <= 2.1

    extract_audio(source, background)
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=660:duration=0.5",
        "-ac", "1", "-ar", "24000", str(speech),
    ])

    mux_dubbed_video(
        source,
        background,
        [(speech, 0.5)],
        output,
        info["duration"],
        background_volume=0.18,
    )
    output_info = probe_media(output)
    assert output.is_file()
    assert 1.9 <= output_info["duration"] <= 2.1
