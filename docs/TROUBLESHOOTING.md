# Troubleshooting

## "Could not reach the Redis worker queue"

Check that the Redis container is healthy and that API/worker use the same REDIS_URL. With Compose, inspect:

   ```bash
   docker compose ps
   docker compose logs redis backend worker
   ```

## Job stays queued

The worker may still be downloading dependencies or model weights. Inspect worker logs. Confirm it is running the zuno queue and shares the same Redis URL and DATA_DIR volume as the API.

## AI dependencies are missing

The API image intentionally does not contain large AI frameworks. The worker must be built from backend/Dockerfile.ai or have backend/requirements-ai.txt installed in its native environment.

## pyannote access denied

Accept the pyannote/speaker-diarization-community-1 model conditions on Hugging Face, set a read token in HF_TOKEN, set ENABLE_DIARIZATION=true, and restart the worker. Without access, all segments use a single editable speaker label.

## CUDA out of memory

Use a smaller ASR_MODEL, reduce WhisperX batch_size in app/tasks.py, close other GPU workloads, or use a CPU worker. Large voice models also require substantial memory.

## Original English dialogue remains audible

The worker may have fallen back to the original audio because Demucs was disabled, unavailable, or failed. Install the AI requirements, keep ENABLE_DEMUCS=true, and inspect worker logs. Source separation can still leave vocal remnants.

## Voice reference too short

The speaker may have too little clean dialogue. Reassign missed turns to the correct speaker, use a longer source video, or add a clean reference workflow in a future version. Do not use another person's voice without permission.

## Dubbing sounds rushed or out of sync

The first version aligns generated lines to detected segment start times but does not yet perform phoneme-level Turkish lip-sync. Correct transcript segmentation and translation length before rendering. Fast speech, overlap, music, and inaccurate diarization all affect timing.
