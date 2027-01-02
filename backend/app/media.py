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


def probe_audio_duration(path: Path) -> float:
    """Return an audio file's duration in seconds using ffprobe."""
    result = run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ], timeout=60)
    try:
        duration = float(result.stdout.strip())
    except (TypeError, ValueError) as exc:
        raise MediaError(f"Could not read generated speech duration for {path.name}.") from exc
    if duration <= 0:
        raise MediaError(f"Generated speech file {path.name} has no usable audio.")
    return duration


def fit_speech_to_slot(
    speech_path: Path,
    slot_seconds: float,
    *,
    max_speed: float = 1.2,
) -> tuple[Path, float, bool]:
    """
    Time-fit a generated line to its source speech window without hard truncation.

    Returns (output_path, tempo_factor, still_overflows). FFmpeg's atempo filter
    changes speaking tempo without a crude cut. If the line would need more than
    max_speed, it remains complete and the caller can surface an overlap warning.
    """
    if slot_seconds <= 0:
        raise MediaError("A speech segment must have a positive time window.")

    original_duration = probe_audio_duration(speech_path)
    if original_duration <= slot_seconds + 0.05:
        return speech_path, 1.0, False

    safe_max_speed = min(max(float(max_speed), 1.0), 1.5)
    tempo_factor = min(original_duration / slot_seconds, safe_max_speed)
    if tempo_factor <= 1.01:
        return speech_path, 1.0, original_duration > slot_seconds + 0.08

    fitted_path = speech_path.with_name(f"{speech_path.stem}.timed.wav")
    run([
        "ffmpeg", "-y", "-i", str(speech_path),
        "-filter:a", f"atempo={tempo_factor:.5f}",
        "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
        str(fitted_path),
    ], timeout=600)
    fitted_duration = probe_audio_duration(fitted_path)
    still_overflows = fitted_duration > slot_seconds + 0.08
    return fitted_path, tempo_factor, still_overflows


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
    *,
    background_volume: float = 1.0,
) -> None:
    if not speech_paths:
        raise MediaError("There are no generated Turkish speech clips to render.")
    if duration <= 0:
        raise MediaError("The output video duration must be positive.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-y", "-i", str(video_path), "-i", str(background_path)]
    for speech_path, _ in speech_paths:
        command.extend(["-i", str(speech_path)])

    bed_volume = min(max(float(background_volume), 0.0), 1.5)
    filters = [f"[1:a]volume={bed_volume:.3f}[bed]"]
    mix_inputs = ["[bed]"]
    for index, (_, start_seconds) in enumerate(speech_paths):
        input_index = index + 2
        delay_ms = max(0, int(start_seconds * 1000))
        label = f"voice{index}"
        filters.append(f"[{input_index}:a]adelay={delay_ms}|{delay_ms},volume=1.0[{label}]")
        mix_inputs.append(f"[{label}]")

    filters.append(
        "".join(mix_inputs)
        + f"amix=inputs={len(mix_inputs)}:duration=longest:dropout_transition=0:normalize=0,"
        + f"alimiter=limit=0.95,atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[outa]"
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
