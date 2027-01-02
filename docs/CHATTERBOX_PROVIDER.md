# Optional Chatterbox Multilingual V3 provider

ZUNO DUB can use Chatterbox Multilingual V3 as an optional Turkish voice-cloning engine. It is kept in a separate container so its Torch and Transformers dependencies do not modify the WhisperX/XTTS worker environment.

## Important status note

Chatterbox supports Turkish (tr) and accepts a reference recording for cross-language voice cloning. The upstream project was retired as of August 2026 and remains an archived open-source research project. It no longer receives upstream support or updates. Treat this provider as experimental and compare the rendered voices on your own material before choosing it for production.

## Start the service

1. Review the Chatterbox project and model terms before deploying.
2. Set these values in the root .env file:

   TTS_PROVIDER=chatterbox
   CHATTERBOX_URL=http://chatterbox:8010
   CHATTERBOX_EXAGGERATION=0.5
   CHATTERBOX_CFG_WEIGHT=0.5

3. Start the full stack with the optional profile:

   docker compose --profile chatterbox up --build

The Chatterbox image downloads its model weights on first start. Keep the chatterbox-model-cache volume so the weights do not need to be downloaded again. The service uses CUDA automatically when it is visible inside the container; otherwise it falls back to CPU, which can be very slow for long videos. A GPU-enabled Docker runtime and compatible Torch build are recommended for practical 22-minute video jobs.

The chatterbox service is internal to the Compose network and is not published as a public host port. It reads voice reference files only from the shared DATA_DIR volume. Do not expose this service directly to the public internet.

## Switch back to XTTS-v2

Set TTS_PROVIDER=xtts. Read and accept the Coqui Public Model License before setting COQUI_TOS_AGREED=1. XTTS remains the default provider.

## Voice controls

CHATTERBOX_EXAGGERATION controls expression intensity, and CHATTERBOX_CFG_WEIGHT controls classifier-free guidance. Both are clamped to 0.0–1.0 by the worker. Start with 0.5 for both; higher exaggeration can make delivery more expressive but may also alter pacing.

The Chatterbox server returns synthesized WAV audio to the worker. ZUNO DUB then applies the same timeline-fit stage, background mix, and MP4 export path used by XTTS.
