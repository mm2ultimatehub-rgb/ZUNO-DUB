# ZUNO DUB

**ZUNO DUB** is a self-hosted video dubbing studio. It creates a Turkish dub from a source video through a reviewable pipeline: audio extraction, speech recognition, speaker diarization, translation, voice-reference preparation, speech synthesis, and video remuxing.

> This repository is a real application scaffold, not a hosted AI service. The web UI and API run locally or on your own server. Long-form transcription and voice synthesis require model downloads and a suitable CPU/GPU worker.

## What is implemented

- React + TypeScript web studio with upload, project status, editable transcript/translation rows, and MP4 download.
- FastAPI backend with file validation, persistent SQLite projects/segments, Redis/RQ job queue, and health checks.
- FFmpeg media probing, audio extraction, and final MP4 muxing.
- WhisperX transcription + word/segment timestamps; optional pyannote speaker diarization through WhisperX when a Hugging Face token and accepted model terms are available.
- Local English-to-Turkish translation with Helsinki-NLP OPUS-MT.
- XTTS-v2 adapter via the maintained coqui-tts package for cross-language Turkish voice cloning from each diarized speaker's own source audio.
- Optional VoxCPM2 adapter for Turkish reference-voice cloning with Apache-2.0 model/code licensing; install its separate dependency file to enable it.
- Optional Demucs two-stem separation to preserve background audio while replacing speech.
- Docker Compose, environment examples, and CI checks.

## Pipeline and honest limitations

1. Upload a video.
2. Analyze its audio with WhisperX.
3. If diarization is enabled, attach speaker IDs. Without a Hugging Face token, segments are assigned to one editable speaker; automatic multi-speaker separation is not claimed.
4. Translate detected speech to Turkish with OPUS-MT. Review and correct every line before rendering.
5. Build a voice reference for each speaker from their source segments. A speaker needs enough clean speech; noisy music, overlap, short utterances, and sound effects reduce cloning quality.
6. Generate Turkish speech with XTTS-v2 using the matching source-speaker reference.
7. Use Demucs' instrumental stem as the background bed when installed. If separation is unavailable, the render can retain the original audio, which may leave original dialogue audible.
8. Mix the generated lines at their original start times and mux the result into an MP4.

Automatic diarization, word alignment, translation, and timing are imperfect. Overlapping dialogue, songs, shouting, background noise, accents, and rapid speech require manual review. The editor is part of the intended workflow, not an optional afterthought.

## Model and license notes

- **WhisperX**: BSD-2-Clause code; diarization uses pyannote's speaker-diarization-community-1 model. Hugging Face access requires accepting that model's conditions and setting HF_TOKEN.
- **OPUS-MT English → Turkish**: Helsinki-NLP/opus-mt-tc-big-en-tr, released under Apache-2.0 OR CC-BY-4.0. The application uses it locally.
- **XTTS-v2**: supports Turkish and cross-language voice cloning, but the model is under the **Coqui Public Model License**. That license is non-commercial. Do not use its weights or outputs for commercial activity unless you have a separate permission/license from the rights holder. The code does not bundle model weights.
- **VoxCPM2**: optional Turkish reference-voice cloning engine under **Apache-2.0**. Install `backend/requirements-voxcpm.txt` and set `TTS_PROVIDER=voxcpm2` to use it. It is a large ~2B model; GPU memory and runtime requirements vary, and CPU processing can be slow.
- **Demucs**: MIT-licensed code. Its model weights and outputs should still be reviewed against the upstream terms before redistribution.
- **Fish Audio** is not enabled by default. Its current community license says public, self-serve hosted voice-generation/voice-cloning services require a separate written license.

Only clone a voice when you have the speaker's permission or another valid legal right. Do not use the application to impersonate, deceive, harass, or create misleading endorsements. Users are responsible for copyright, privacy, and likeness rights in their video, audio, and voice references.

## Requirements

- Node.js 20+
- Python 3.11
- FFmpeg (including ffprobe)
- Redis 7+
- For AI jobs: NVIDIA GPU recommended; CPU can work but may be very slow. Allow substantial disk space for model caches and uploaded videos.
- For automatic speaker diarization: Hugging Face read token with access to pyannote/speaker-diarization-community-1.

## Quick start (local)

1. Copy .env.example to .env and review every setting.
2. Start infrastructure and app:

   ```bash
   docker compose up --build
   ```

3. Open http://localhost:5173. API docs: http://localhost:8000/docs.

The default Docker image intentionally contains the API dependencies only. AI dependencies and large model weights are installed separately in the worker image/profile. Follow docs/AI_SETUP.md before starting AI jobs.

For native GPU installs, follow your matching PyTorch/CUDA instructions first, then install backend/requirements-ai.txt. To enable VoxCPM2, additionally install backend/requirements-voxcpm.txt. Do not install a random CUDA wheel into an incompatible driver environment.

## Configuration

See .env.example. Important settings:

- DATA_DIR: persistent media/database directory.
- REDIS_URL: Redis connection used by API and worker.
- ASR_MODEL: WhisperX model size (default: medium).
- HF_TOKEN: optional token for pyannote diarization.
- ENABLE_DIARIZATION: enable automatic speaker labeling only after model access is granted.
- ENABLE_DEMUCS: separate speech from background audio when installed.
- XTTS_MODEL_NAME: XTTS-v2 model identifier.
- TTS_PROVIDER: choose `xtts`, experimental `chatterbox`, or optional `voxcpm2`.
- VOXCPM_MODEL_NAME: VoxCPM2 model identifier when using that provider.
- MAX_UPLOAD_MB: upload limit.

## Project layout

    frontend/       React + TypeScript studio
    backend/app/    FastAPI API, persistence, queue, AI pipeline
    docs/           AI setup, architecture, free resources, troubleshooting
    .github/        CI workflow

## Development checks

- Frontend: cd frontend && npm install && npm run build
- Backend: cd backend && python -m compileall app
- API tests: cd backend && pip install -r requirements.txt && pytest

## Current release state

Initial working foundation. This is not yet a one-click public hosted service. AI model dependencies, gated diarization access, GPU capacity, model licensing, and real sample-video quality testing must be completed on the deployment machine before calling it production-ready.
