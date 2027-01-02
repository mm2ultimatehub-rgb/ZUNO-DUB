import json
import logging
import os
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from sqlmodel import Session, select

from .config import settings
from .db import Project, Segment, engine
from .media import extract_audio, fit_speech_to_slot, mux_dubbed_video, probe_media, run

logger = logging.getLogger("zuno.tasks")


def _synthesize_chatterbox(text: str, reference_audio: Path, target_path: Path) -> None:
    """Ask the isolated Chatterbox service for one Turkish cloned-voice segment."""
    payload = json.dumps({
        "text": text,
        "language_id": "tr",
        "audio_prompt_path": str(reference_audio),
        "exaggeration": min(max(settings.chatterbox_exaggeration, 0.0), 1.0),
        "cfg_weight": min(max(settings.chatterbox_cfg_weight, 0.0), 1.0),
    }).encode("utf-8")
    request = urllib.request.Request(
        settings.chatterbox_url.rstrip("/") + "/synthesize",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=900) as response:
            audio_bytes = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[-1500:]
        raise RuntimeError(f"Chatterbox synthesis failed ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            "Chatterbox service is unavailable. Start it with Docker Compose profile 'chatterbox' "
            "and set TTS_PROVIDER=chatterbox."
        ) from exc

    if not audio_bytes.startswith(b"RIFF") or len(audio_bytes) < 44:
        raise RuntimeError("Chatterbox returned an invalid WAV response.")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(audio_bytes)


def _synthesize_voxcpm2(synthesizer, text: str, reference_audio: Path, target_path: Path) -> None:
    """Generate one Turkish line with the Apache-2.0 VoxCPM2 reference-voice model."""
    try:
        import soundfile as sf
    except ImportError as exc:
        raise RuntimeError(
            "VoxCPM2 audio dependencies are missing. Install backend/requirements-voxcpm.txt."
        ) from exc

    waveform = synthesizer.generate(
        text=text,
        reference_wav_path=str(reference_audio),
        cfg_value=min(max(settings.voxcpm_cfg_value, 0.1), 5.0),
        inference_timesteps=min(max(settings.voxcpm_inference_timesteps, 1), 30),
    )
    sample_rate = int(getattr(synthesizer.tts_model, "sample_rate", 48000))
    if sample_rate <= 0:
        raise RuntimeError("VoxCPM2 returned an invalid sample rate.")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(target_path), waveform, sample_rate, subtype="PCM_16")


def _project_dir(project_id: str) -> Path:
    path = settings.data_dir / "work" / project_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_speaker_key(speaker_id: str) -> str:
    """Make model-provided speaker labels safe for use as filesystem names."""
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", speaker_id).strip("._-")
    return safe[:64] or "speaker"


def _set_project(project_id: str, **values: object) -> None:
    with Session(engine) as session:
        project = session.get(Project, project_id)
        if project is None:
            return
        for key, value in values.items():
            setattr(project, key, value)
        project.updated_at = datetime.now(timezone.utc)
        session.add(project)
        session.commit()


def _get_project(project_id: str) -> Project:
    with Session(engine) as session:
        project = session.get(Project, project_id)
        if project is None:
            raise RuntimeError("Project no longer exists.")
        return project


def _transcribe(audio_path: Path) -> tuple[list[dict], str, list[str]]:
    try:
        import torch
        import whisperx
    except ImportError as exc:
        raise RuntimeError(
            "AI dependencies are not installed in the worker. Follow docs/AI_SETUP.md "
            "and install backend/requirements-ai.txt in the worker environment."
        ) from exc

    device = "cuda" if torch.cuda.is_available() else "cpu"
    compute_type = "float16" if device == "cuda" else "int8"
    model = whisperx.load_model(settings.asr_model, device, compute_type=compute_type)
    audio = whisperx.load_audio(str(audio_path))
    result = model.transcribe(audio, batch_size=8)
    del model

    warnings: list[str] = []
    language = result.get("language") or settings.source_language
    if not str(language).lower().startswith("en"):
        raise RuntimeError("This release detected source language " + str(language) + "; English to Turkish only.")

    try:
        align_model, metadata = whisperx.load_align_model(language_code=language, device=device)
        result = whisperx.align(
            result.get("segments", []),
            align_model,
            metadata,
            audio,
            device,
            return_char_alignments=False,
        )
        del align_model
    except Exception as exc:
        warnings.append(f"Word alignment was unavailable; using speech-recognition segment timestamps. {exc}")
        logger.warning("WhisperX alignment skipped: %s", exc)

    if settings.enable_diarization and settings.hf_token:
        try:
            from whisperx.diarize import DiarizationPipeline
            diarizer = DiarizationPipeline(token=settings.hf_token, device=device)
            diarization = diarizer(audio)
            result = whisperx.assign_word_speakers(diarization, result)
            del diarizer
        except Exception as exc:
            warnings.append(
                "Speaker diarization failed; segments were assigned to one editable speaker. "
                "Check HF_TOKEN and access to pyannote/speaker-diarization-community-1. "
                + str(exc)
            )
            logger.exception("Diarization failed")
    else:
        warnings.append(
            "Automatic speaker diarization is off. All lines start as Speaker 1; "
            "install model access and enable ENABLE_DIARIZATION to detect multiple speakers."
        )

    segments: list[dict] = []
    for item in result.get("segments", []):
        text = (item.get("text") or "").strip()
        start = float(item.get("start") or 0)
        end = float(item.get("end") or 0)
        if not text or end <= start:
            continue
        speaker = item.get("speaker") or "speaker_1"
        words = item.get("words") or []
        probabilities = [float(w["score"]) for w in words if w.get("score") is not None]
        segments.append({
            "start": start,
            "end": end,
            "speaker_id": str(speaker),
            "original_text": text,
            "confidence": sum(probabilities) / len(probabilities) if probabilities else None,
        })
    return segments, language, warnings


def _translate_lines(lines: list[str]) -> list[str]:
    try:
        import torch
        from transformers import MarianMTModel, MarianTokenizer
    except ImportError as exc:
        raise RuntimeError(
            "Translation dependencies are missing. Install backend/requirements-ai.txt in the worker."
        ) from exc

    tokenizer = MarianTokenizer.from_pretrained(settings.translation_model)
    model = MarianMTModel.from_pretrained(settings.translation_model)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)
    translated: list[str] = []

    for offset in range(0, len(lines), 8):
        batch = lines[offset:offset + 8]
        encoded = tokenizer(batch, return_tensors="pt", padding=True, truncation=True, max_length=384)
        encoded = {key: value.to(device) for key, value in encoded.items()}
        with torch.inference_mode():
            generated = model.generate(
                **encoded,
                max_new_tokens=256,
                num_beams=4,
                early_stopping=True,
            )
        translated.extend(tokenizer.batch_decode(generated, skip_special_tokens=True))

    del model
    import gc
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return [text.strip() for text in translated]


def analyze_project(project_id: str) -> None:
    try:
        project = _get_project(project_id)
        work_dir = _project_dir(project_id)
        audio_path = work_dir / "source-audio.wav"
        _set_project(project_id, status="processing", stage="Extracting audio", progress=5, error_message=None)
        extract_audio(Path(project.source_path), audio_path)
        _set_project(project_id, stage="Recognizing speech", progress=20)

        raw_segments, detected_language, warnings = _transcribe(audio_path)
        if not raw_segments:
            raise RuntimeError("No speech was detected. Try a clearer video or a different ASR model.")

        _set_project(project_id, stage="Translating to Turkish", progress=65)
        translations = _translate_lines([row["original_text"] for row in raw_segments])

        with Session(engine) as session:
            existing = session.exec(select(Segment).where(Segment.project_id == project_id)).all()
            for row in existing:
                session.delete(row)
            for row, translation in zip(raw_segments, translations):
                session.add(Segment(
                    project_id=project_id,
                    start=row["start"],
                    end=row["end"],
                    speaker_id=row["speaker_id"],
                    original_text=row["original_text"],
                    translated_text=translation,
                    confidence=row["confidence"],
                ))
            session.commit()

        message = "Analysis ready for review."
        if warnings:
            message += " " + " ".join(warnings)
        _set_project(
            project_id,
            status="ready",
            stage=message,
            progress=100,
            source_language=detected_language,
            updated_at=datetime.now(timezone.utc),
        )
    except Exception as exc:
        logger.exception("Analysis failed for %s", project_id)
        _set_project(project_id, status="failed", stage="Analysis failed", error_message=str(exc))


def _build_voice_reference(
    audio_path: Path,
    project_id: str,
    speaker_id: str,
    speaker_segments: list[Segment],
) -> Path:
    ref_dir = _project_dir(project_id) / "voice_refs"
    ref_dir.mkdir(parents=True, exist_ok=True)
    safe_speaker = _safe_speaker_key(speaker_id)
    parts_dir = ref_dir / safe_speaker
    parts_dir.mkdir(parents=True, exist_ok=True)
    selected = sorted(speaker_segments, key=lambda row: row.end - row.start, reverse=True)
    parts: list[Path] = []
    total = 0.0

    for index, segment in enumerate(selected):
        duration = min(max(segment.end - segment.start, 0.0), 12.0)
        if duration < 0.6:
            continue
        part = parts_dir / f"part_{index:04d}.wav"
        run([
            "ffmpeg", "-y", "-ss", f"{segment.start:.3f}", "-t", f"{duration:.3f}",
            "-i", str(audio_path), "-vn", "-ac", "1", "-ar", "24000",
            "-c:a", "pcm_s16le", str(part),
        ], timeout=300)
        parts.append(part)
        total += duration
        if total >= 14.0:
            break

    if total < 6.0 or not parts:
        raise RuntimeError(
            f"{speaker_id} has only {total:.1f}s of usable reference speech. "
            "A voice reference needs at least about 6 seconds; edit speaker assignments or provide cleaner source audio."
        )

    list_file = parts_dir / "concat.txt"
    list_file.write_text(
        "".join(f"file '{part.name}'\n" for part in parts),
        encoding="utf-8",
    )
    reference = ref_dir / f"{safe_speaker}.wav"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
        "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(reference),
    ], timeout=300)
    return reference


def _make_background(audio_path: Path, project_id: str) -> tuple[Path, str, float]:
    """Return the background stem, a user-facing note, and its mix level.

    A Demucs instrumental stem can stay at full level. If source dialogue is
    still present, lower the source mix so it does not overpower the Turkish dub.
    """
    if settings.enable_demucs and shutil.which("python"):
        try:
            output_dir = _project_dir(project_id) / "stems"
            run([
                "python", "-m", "demucs.separate",
                "-n", "htdemucs",
                "--two-stems", "vocals",
                "-o", str(output_dir),
                str(audio_path),
            ], timeout=14400)
            candidate = output_dir / "htdemucs" / audio_path.stem / "no_vocals.wav"
            if candidate.exists():
                return candidate, "Background music and effects were separated with Demucs.", 0.95
            return (
                audio_path,
                "Demucs did not produce an instrumental stem; the original mix was lowered, so some source dialogue may remain faintly audible.",
                0.18,
            )
        except Exception as exc:
            logger.warning("Demucs separation unavailable: %s", exc)
            return (
                audio_path,
                "Demucs separation failed; the original mix was lowered, so some source dialogue may remain faintly audible.",
                0.18,
            )
    return (
        audio_path,
        "Demucs is disabled; the original mix was lowered, so some source dialogue may remain faintly audible.",
        0.18,
    )


def dub_project(project_id: str) -> None:
    try:
        project = _get_project(project_id)
        with Session(engine) as session:
            segments = session.exec(
                select(Segment).where(Segment.project_id == project_id).order_by(Segment.start)
            ).all()

        ready_segments = [segment for segment in segments if segment.translated_text.strip()]
        if not ready_segments:
            raise RuntimeError("There are no Turkish translations to render.")

        provider = settings.tts_provider.strip().lower()
        if provider not in {"xtts", "chatterbox", "voxcpm2"}:
            raise RuntimeError("TTS_PROVIDER must be 'xtts', 'chatterbox', or 'voxcpm2'.")

        torch = None
        synthesizer = None
        VoxCPM = None
        if provider == "xtts":
            if not settings.coqui_tos_agreed:
                raise RuntimeError(
                    "XTTS-v2 requires explicit acceptance of the Coqui Public Model License. "
                    "Read https://coqui.ai/cpml and set COQUI_TOS_AGREED=1 only after you accept its terms."
                )
            os.environ["COQUI_TOS_AGREED"] = "1"
            try:
                import torch as torch_module
                from TTS.api import TTS
            except ImportError as exc:
                raise RuntimeError(
                    "XTTS-v2 dependencies are missing. Install backend/requirements-ai.txt in the worker "
                    "and review the Coqui Public Model License before using the model."
                ) from exc
            torch = torch_module
        elif provider == "voxcpm2":
            if project.target_language.lower() != "tr":
                raise RuntimeError("The VoxCPM2 provider in this release is configured for Turkish output.")
            try:
                import torch as torch_module
                from voxcpm import VoxCPM as VoxCPMModel
            except ImportError as exc:
                raise RuntimeError(
                    "VoxCPM2 dependencies are missing. Install backend/requirements-voxcpm.txt "
                    "after installing the matching PyTorch build."
                ) from exc
            torch = torch_module
            VoxCPM = VoxCPMModel
        elif project.target_language.lower() != "tr":
            raise RuntimeError("The optional Chatterbox provider is currently configured for Turkish output.")

        work_dir = _project_dir(project_id)
        audio_path = work_dir / "source-audio.wav"
        if not audio_path.exists():
            extract_audio(Path(project.source_path), audio_path)

        _set_project(project_id, status="rendering", stage="Preparing character voices", progress=5, error_message=None)

        speakers: dict[str, list[Segment]] = {}
        for segment in ready_segments:
            speakers.setdefault(segment.speaker_id or "speaker_1", []).append(segment)

        references: dict[str, Path] = {}
        for speaker_id, speaker_segments in speakers.items():
            references[speaker_id] = _build_voice_reference(
                audio_path, project_id, speaker_id, speaker_segments
            )

        _set_project(project_id, stage="Loading Turkish voice model", progress=20)
        if provider == "xtts":
            tts_device = "cuda" if torch.cuda.is_available() else "cpu"
            synthesizer = TTS(settings.xtts_model_name).to(tts_device)
        elif provider == "voxcpm2":
            tts_device = "cuda" if torch.cuda.is_available() else "cpu"
            try:
                synthesizer = VoxCPM.from_pretrained(
                    settings.voxcpm_model_name,
                    load_denoiser=False,
                    optimize=False,
                    device=tts_device,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Could not load VoxCPM2 on {tts_device}. Check model download, available memory, "
                    "and the matching PyTorch installation. CPU mode is supported but can be very slow. "
                    f"Original error: {exc}"
                ) from exc
        else:
            try:
                health_request = urllib.request.Request(settings.chatterbox_url.rstrip("/") + "/health")
                with urllib.request.urlopen(health_request, timeout=5) as response:
                    health_payload = json.loads(response.read().decode("utf-8"))
                if not health_payload.get("ready"):
                    raise RuntimeError("Chatterbox model is not ready on the synthesis service.")
            except Exception as exc:
                raise RuntimeError(
                    "Chatterbox service is not ready. Start the optional chatterbox profile and verify its model download."
                ) from exc
        generated: list[tuple[Path, float]] = []
        count = len(ready_segments)
        compressed_lines = 0
        overflow_lines = 0

        for index, segment in enumerate(ready_segments):
            speaker_id = segment.speaker_id or "speaker_1"
            target = work_dir / "dub_clips" / f"segment_{segment.id:06d}.wav"
            target.parent.mkdir(parents=True, exist_ok=True)
            if provider == "xtts":
                synthesizer.tts_to_file(
                    text=segment.translated_text,
                    file_path=str(target),
                    speaker_wav=str(references[speaker_id]),
                    language=project.target_language,
                )
            elif provider == "voxcpm2":
                _synthesize_voxcpm2(synthesizer, segment.translated_text, references[speaker_id], target)
            else:
                _synthesize_chatterbox(segment.translated_text, references[speaker_id], target)

            slot_seconds = max(0.25, float(segment.end) - float(segment.start))
            timed_path, tempo_factor, overflows = fit_speech_to_slot(
                target,
                slot_seconds,
                max_speed=settings.max_tts_speed,
            )
            generated.append((timed_path, segment.start))
            if tempo_factor > 1.01:
                compressed_lines += 1
            if overflows:
                overflow_lines += 1

            progress = 25 + int(((index + 1) / count) * 55)
            _set_project(
                project_id,
                stage=f"Generating and timing Turkish dialogue ({index + 1}/{count})",
                progress=progress,
            )

        if synthesizer is not None:
            del synthesizer
        background_path, background_note, background_volume = _make_background(audio_path, project_id)
        _set_project(project_id, stage="Mixing and exporting MP4", progress=88)
        duration = project.duration_seconds
        if not duration:
            duration = float(probe_media(Path(project.source_path))["duration"])
        output_path = settings.data_dir / "outputs" / f"{project_id}-tr-dub.mp4"
        mux_dubbed_video(
            Path(project.source_path),
            background_path,
            generated,
            output_path,
            float(duration),
            background_volume=background_volume,
        )

        notes = [background_note]
        if compressed_lines:
            notes.append(f"Timeline fitting adjusted the tempo of {compressed_lines} Turkish lines (maximum configured factor: {settings.max_tts_speed:.2f}x).")
        if overflow_lines:
            notes.append(f"{overflow_lines} line(s) still extend beyond the original speaking window; review their transcript timing or translation length.")
        _set_project(
            project_id,
            status="completed",
            stage=" ".join(notes),
            progress=100,
            output_path=str(output_path),
        )
    except Exception as exc:
        logger.exception("Dubbing failed for %s", project_id)
        _set_project(project_id, status="failed", stage="Dubbing failed", error_message=str(exc))
