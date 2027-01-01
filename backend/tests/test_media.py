from pathlib import Path
import shutil

import pytest

from app.media import MediaError, extract_audio, mux_dubbed_video, probe_media, run


def test_probe_reports_missing_ffprobe_input_as_media_error():
    with pytest.raises(MediaError):
        probe_media(Path("/definitely/not/a/real/video.mp4"))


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

    mux_dubbed_video(source, background, [(speech, 0.5)], output, info["duration"])
    output_info = probe_media(output)
    assert output.is_file()
    assert 1.9 <= output_info["duration"] <= 2.1
