import json
import subprocess
from pathlib import Path
from typing import Any


class MediaError(RuntimeError):
    pass


def run(command: list[str], *, timeout: int = 7200) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise MediaError(f"Required program not found: {command[0]}. Install FFmpeg and ensure it is on PATH.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc))[-4000:]
        raise MediaError(f"Media command failed: {detail}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"Media command timed out after {timeout} seconds.") from exc


def probe_media(path: Path) -> dict[str, Any]:
    result = run([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ], timeout=120)
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError("Could not parse ffprobe output.") from exc

    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise MediaError("The uploaded file does not contain a video stream.")
    if audio is None:
        raise MediaError("The uploaded video has no audio stream to dub.")

    duration = float((data.get("format") or {}).get("duration") or video.get("duration") or 0)
    if duration <= 0:
        raise MediaError("Could not determine the video's duration.")
    return {"duration": duration, "video": video, "audio": audio, "format": data.get("format", {})}


def extract_audio(video_path: Path, audio_path: Path) -> None:
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    run([
        "ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1",
        "-ar", "16000", "-c:a", "pcm_s16le", str(audio_path),
    ], timeout=7200)


def mux_dubbed_video(
    video_path: Path,
    background_path: Path,
    speech_paths: list[tuple[Path, float]],
    output_path: Path,
    duration: float,
) -> None:
    if not speech_paths:
        raise MediaError("There are no generated Turkish speech clips to render.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-y", "-i", str(video_path), "-i", str(background_path)]
    for speech_path, _ in speech_paths:
        command.extend(["-i", str(speech_path)])

    filters = ["[1:a]volume=1.0[bed]"]
    mix_inputs = ["[bed]"]
    for index, (speech_path, start_seconds) in enumerate(speech_paths):
        input_index = index + 2
        delay_ms = max(0, int(start_seconds * 1000))
        label = f"voice{index}"
        filters.append(f"[{input_index}:a]adelay={delay_ms}|{delay_ms},volume=1.0[{label}]")
        mix_inputs.append(f"[{label}]")

    filters.append(
        "".join(mix_inputs)
        + f"amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=2:normalize=0,"
        + f"atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[outa]"
    )
    filter_script = output_path.with_suffix(".filter.txt")
    filter_script.write_text(";".join(filters), encoding="utf-8")

    command.extend([
        "-filter_complex_script", str(filter_script),
        "-map", "0:v:0", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", "-t", f"{duration:.3f}", str(output_path),
    ])
    try:
        run(command, timeout=14400)
    finally:
        filter_script.unlink(missing_ok=True)
