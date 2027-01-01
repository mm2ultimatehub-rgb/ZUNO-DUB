from pathlib import Path

import pytest

from app.media import MediaError, probe_media


def test_probe_reports_missing_ffprobe_input_as_media_error():
    with pytest.raises(MediaError):
        probe_media(Path("/definitely/not/a/real/video.mp4"))
