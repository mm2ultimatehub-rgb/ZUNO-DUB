# Free and open-source resources for ZUNO DUB

This guide distinguishes free model weights/software from free hosted compute. Free does not mean unlimited GPU time.

## Already available in this repository

- **WhisperX**: local speech recognition and timestamps; no per-minute speech API bill. A GPU is recommended for long videos.
- **Helsinki-NLP OPUS-MT English → Turkish**: local machine translation; once downloaded, it runs on the worker.
- **FFmpeg**: local audio extraction, timeline fitting, mixing, and MP4 export.
- **Demucs**: optional local source-vocal separation. CPU execution may be slow.
- **pyannote speaker diarization**: the model weights are gated, but the access flow uses a Hugging Face account/token and acceptance of the model conditions rather than a paid API. Set `HF_TOKEN` and `ENABLE_DIARIZATION=true` only after access is granted. Without this, speaker labels remain a single editable speaker.

## Free voice-cloning model: VoxCPM2

VoxCPM2 is an optional voice engine with Turkish support and reference-audio voice cloning. Its upstream code/model is published under Apache-2.0. The model is about 2B parameters, so it is not a lightweight mobile model. Its upstream benchmark reports an 8 GB GPU-memory result on an RTX 4090; actual memory use and speed depend on the GPU, precision, and runtime. CPU inference is supported by the project but can be very slow.

Install the optional dependency after installing the AI worker requirements and a matching PyTorch build:

```bash
pip install -r backend/requirements-voxcpm.txt
```

Then set these values in `.env`:

```dotenv
TTS_PROVIDER=voxcpm2
VOXCPM_MODEL_NAME=openbmb/VoxCPM2
VOXCPM_CFG_VALUE=2.0
VOXCPM_INFERENCE_TIMESTEPS=10
```

The first run downloads model weights and caches them. Set up a persistent model cache so the download is not repeated. For Docker Compose, set `INSTALL_VOXCPM2=1` in `.env` and run `docker compose build worker` before starting the services. The repository's default Docker worker uses CPU-only PyTorch; GPU builds require the correct CUDA PyTorch wheel index and NVIDIA container runtime. VoxCPM2 is an optional provider; XTTS and the experimental Chatterbox path remain available as separate choices.

## Free GPU options (with real limits)

### Kaggle Notebooks

Kaggle's free notebook tier provides access to a P100 GPU when capacity is available. Sessions are time-limited (currently documented as up to 12 hours), GPU availability can involve queueing, and the notebook is not a persistent web server. This is the most practical free option for manually running a batch job, not a dependable always-on ZUNO DUB backend. Keep source videos and generated MP4s backed up outside the temporary session.

### Hugging Face ZeroGPU

A free registered account currently receives 5 GPU minutes per day. That is useful for testing a short voice sample or a demo, not for dubbing an entire 22-minute video.

### Enpe AI TTS (non-cloning fallback)

The Enpe AI TTS project offers a small offline ONNX Turkish TTS package with a set of fixed voices and an Apache-2.0 license. It can provide spoken Turkish without a paid API, but it does **not** clone the original characters' voices. Treat it as a fallback when character-matched voice cloning is not essential; its published quality/speed claims are project-reported rather than independently benchmarked here.

### Google Colab

Do not use Colab's free managed runtime as the ZUNO DUB voice-cloning backend. Google's published usage restrictions prohibit deepfake generation on the free managed service and also restrict using free runtimes as a remote web UI or content-generation service.

## What is not free

There is no dependable, unlimited, always-on free GPU host for 22-minute multi-speaker dubbing. The source video, model weights, generated audio, and MP4 also need storage. A static frontend can be hosted cheaply/free, but that does not provide the GPU worker or persistent media storage.

For a free workflow, the realistic setup is: run the web/API stack on your own machine or a low-cost host, use Kaggle manually when a free GPU is available, and download the finished MP4 back to your device. If running entirely on a local computer, a sufficiently capable GPU is strongly recommended.
