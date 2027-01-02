# Architecture

## Services

- Web: React + TypeScript + Vite, packaged as static files behind Nginx.
- API: FastAPI handles uploads, project state, transcript editing, and job creation.
- Queue: Redis + RQ keeps long-running AI work out of HTTP request handlers.
- Worker: Python performs media processing and model inference.
- Persistence: SQLite stores project metadata and transcript segments; a shared data volume stores media files.
- Media: FFmpeg/ffprobe validates files, extracts audio, fits generated dialogue to timeline windows, and muxes the completed MP4.

## Analysis job

1. Validate a video stream and audio stream with ffprobe during upload.
2. Extract mono 16 kHz WAV audio.
3. Run WhisperX ASR and align speech segments where a supported aligner exists.
4. Optionally run pyannote diarization through WhisperX.
5. Translate each segment with the local OPUS-MT English-to-Turkish model.
6. Persist original text, translated text, speaker ID, confidence, and start/end times.

## Dubbing job

1. Group transcript segments by speaker ID.
2. Extract up to about 14 seconds of source speech per speaker for a voice reference; require at least six seconds.
3. Load XTTS-v2 once and generate Turkish audio for each reviewed translation.
4. Compare every generated line with its source segment window. Lines that are slightly long are tempo-fitted without hard truncation; lines that still exceed the configured limit are reported rather than silently cut.
5. Attempt Demucs two-stem separation. Use its instrumental/no-vocals stem when available; otherwise lower the original audio bed so source dialogue is less dominant.
6. Mix the generated lines at their original start times, apply a final limiter, and mux audio with the original video stream.

## Persistence and recovery

Project state is stored in SQLite; uploaded media, work files, generated clips, and completed MP4s live beneath DATA_DIR. Redis jobs can be inspected with standard RQ tooling. Back up DATA_DIR before moving or rebuilding the stack.

## Security boundary

The first release is a single-user self-hosted workspace. It is not safe to expose directly to the public internet without authentication, authorization, rate limiting, upload quotas, CSRF/security headers, and tenant-isolated storage. Put it behind a private network or an access gateway. Do not put Hugging Face tokens or other secrets in frontend variables.
