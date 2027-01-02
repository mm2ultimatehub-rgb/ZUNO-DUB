# AI worker setup

ZUNO DUB separates its lightweight web/API services from the model worker. This keeps the browser responsive while long video jobs run in a queue.

## 1. CPU-first Docker setup

1. Install Docker Engine and the Docker Compose plugin.
2. Copy .env.example to .env.
3. Review model licenses and set HF_TOKEN if you want automatic speaker diarization.
4. Run docker compose up --build.

The default worker image installs CPU PyTorch. It is intended for an initial self-hosted test and can be very slow on a 22-minute film. Model weights are downloaded on first use and cached in the model-cache volume.

## 2. Native GPU setup

For better performance, use a Linux host with a supported NVIDIA driver and a PyTorch build that matches the installed CUDA runtime. Do not copy a CUDA install command blindly from another machine.

1. Install Python 3.11 and FFmpeg.
2. Create and activate a virtual environment.
3. Install API dependencies.
4. Install the matching PyTorch and torchaudio build from the official PyTorch selector. For PyTorch 2.9 or newer, install the matching torchcodec wheel too.
5. Install the AI dependencies, including the maintained coqui-tts package.

    cd backend
    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    pip install -r requirements-ai.txt

Run API and worker in separate terminals:

    uvicorn app.main:app --host 0.0.0.0 --port 8000
    python worker.py

Redis must be running and REDIS_URL must point to it. Start the frontend with npm install and npm run dev from frontend/.

## 3. Automatic speaker diarization

WhisperX uses pyannote for speaker labeling. The model is gated:

1. Sign in to Hugging Face.
2. Open pyannote/speaker-diarization-community-1 and accept its conditions.
3. Create a read token.
4. Set HF_TOKEN in .env and ENABLE_DIARIZATION=true.
5. Restart the worker.

Without this token, the first version still transcribes and translates, but all utterances start in one editable speaker profile. It does not pretend to have automatically identified multiple speakers.

## 4. Translation

The initial pipeline targets English-to-Turkish only. It downloads Helsinki-NLP/opus-mt-tc-big-en-tr on first use. The app deliberately provides a transcript review step because model translation can miss jokes, names, idioms, context, and dubbing-length constraints.

## 5. Voice cloning

The current adapter uses XTTS-v2 through the maintained coqui-tts Python package (the import path remains TTS.api) with a reference assembled from the original voice's speech segments. It needs at least about six seconds of usable reference audio per speaker. Clean dialogue produces better results than music-heavy, overlapping, or noisy clips.

XTTS-v2 supports Turkish cross-language cloning, but its model weights are licensed under the Coqui Public Model License (CPML), which is non-commercial by default. Before first use, read https://coqui.ai/cpml. Only after you accept the applicable terms, set COQUI_TOS_AGREED=1 in .env and restart the worker. Commercial use requires a separate commercial license from Coqui. Model weights are not stored in this repository.

The app requires the user to confirm that they have rights or permission to process the uploaded video and clone its speakers. Only use voice references with the speaker's consent or another valid legal basis.

### Optional free/open VoxCPM2 provider

VoxCPM2 supports Turkish reference-audio voice cloning and is published under Apache-2.0. It is an optional alternative to XTTS-v2 that avoids XTTS's Coqui Public Model License. The model is approximately 2B parameters and needs substantially more resources than a small fixed-voice TTS engine. CPU inference is possible but can be very slow; a supported GPU is recommended.

Install its separate dependency file after the base AI requirements and after selecting a PyTorch build compatible with your CPU/CUDA host:

    pip install -r requirements-voxcpm.txt

Set the provider and optional generation controls in the root `.env`:

    TTS_PROVIDER=voxcpm2
    VOXCPM_MODEL_NAME=openbmb/VoxCPM2
    VOXCPM_CFG_VALUE=2.0
    VOXCPM_INFERENCE_TIMESTEPS=10

The model downloads on first use and is cached under the Hugging Face model cache. Keep that cache on persistent storage. The worker disables the upstream compile warm-up for safer background-job execution. Actual memory use and speed depend on the GPU and installed PyTorch build; check available memory before processing a long film.

For Docker Compose, set `INSTALL_VOXCPM2=1` in `.env`, then rebuild the worker with `docker compose build worker`. The default image intentionally remains CPU-only; for an NVIDIA GPU build, set `PYTORCH_INDEX_URL` to the exact CUDA wheel index matching your driver and PyTorch version, and configure Docker's NVIDIA runtime. Do not guess the CUDA index. On a CPU-only host, the provider can run but will be slow.


## 6. Dialogue timing and background mix

Generated Turkish lines are compared with the source segment's start/end window. If a line runs long, FFmpeg's tempo filter gently speeds it up (default maximum 1.20x) rather than cutting off the end. Lines that still exceed their source window are left complete and reported in the project's final status so the user can adjust the transcript timing or shorten the translation.

When Demucs succeeds, the worker uses its no-vocals stem as the background bed. When separation is unavailable or disabled, the original audio is mixed at a lower level (default 0.18) so source dialogue is less likely to overpower the Turkish voice. This fallback cannot perfectly remove the original speech; use Demucs for cleaner separation.

Adjust MAX_TTS_SPEED in .env to tune the maximum tempo increase. The worker clamps it between 1.0x and 1.5x. Higher values may make speech sound unnatural.

## 7. Model sizing

- ASR_MODEL=tiny or base: faster, lower recognition quality.
- ASR_MODEL=small or medium: practical starting point.
- ASR_MODEL=large-v3: higher resource use; test against your GPU memory.
- Reduce WhisperX batch size in backend/app/tasks.py if CUDA out-of-memory errors occur.

A 22-minute video is processed in a background job. Runtime depends on model size, GPU, source audio quality, diarization, translation, and the number of speech turns.
