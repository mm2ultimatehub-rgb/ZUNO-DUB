import logging
import os
import threading
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path

import soundfile as sf
import torch
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

logger = logging.getLogger("zuno.chatterbox")
DATA_ROOT = Path(os.getenv("DATA_DIR", "/data")).resolve()
MODEL = None
MODEL_LOCK = threading.Lock()


class SynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    language_id: str = Field(default="tr", min_length=2, max_length=8)
    audio_prompt_path: str = Field(min_length=1, max_length=2048)
    exaggeration: float = Field(default=0.5, ge=0.0, le=1.0)
    cfg_weight: float = Field(default=0.5, ge=0.0, le=1.0)


def _load_model():
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS

    requested_device = os.getenv("CHATTERBOX_DEVICE", "auto").lower()
    if requested_device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    elif requested_device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CHATTERBOX_DEVICE=cuda was requested, but CUDA is unavailable in this container.")
    else:
        device = requested_device
    model_version = os.getenv("CHATTERBOX_T3_MODEL", "v3").lower()
    if model_version != "v3":
        raise RuntimeError("This service release is pinned to Chatterbox Multilingual V3.")
    logger.info("Loading Chatterbox Multilingual V3 on %s", device)
    return ChatterboxMultilingualTTS.from_pretrained(device=device, t3_model="v3")


@asynccontextmanager
async def lifespan(_: FastAPI):
    global MODEL
    MODEL = _load_model()
    yield
    MODEL = None


app = FastAPI(
    title="ZUNO DUB Chatterbox Service",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "ready": MODEL is not None,
        "provider": "chatterbox-multilingual-v3",
        "device": os.getenv("CHATTERBOX_DEVICE", "auto"),
    }


@app.post("/synthesize")
def synthesize(payload: SynthesisRequest) -> Response:
    if MODEL is None:
        raise HTTPException(status_code=503, detail="Chatterbox model is not loaded.")
    if payload.language_id.lower() != "tr":
        raise HTTPException(status_code=422, detail="This ZUNO DUB service currently accepts Turkish output only.")

    reference = Path(payload.audio_prompt_path).expanduser().resolve()
    if not reference.is_relative_to(DATA_ROOT) or not reference.is_file():
        raise HTTPException(status_code=400, detail="Voice reference must be an existing file inside the shared DATA_DIR.")
    if reference.suffix.lower() not in {".wav", ".flac", ".ogg"}:
        raise HTTPException(status_code=415, detail="Voice reference must be WAV, FLAC, or OGG audio.")

    try:
        with MODEL_LOCK:
            waveform = MODEL.generate(
                payload.text,
                language_id="tr",
                audio_prompt_path=str(reference),
                exaggeration=payload.exaggeration,
                cfg_weight=payload.cfg_weight,
            )
        audio = waveform.squeeze().detach().cpu().numpy()
        output = BytesIO()
        sf.write(output, audio, MODEL.sr, format="WAV", subtype="PCM_16")
        return Response(content=output.getvalue(), media_type="audio/wav")
    except Exception as exc:
        logger.exception("Chatterbox synthesis failed")
        raise HTTPException(status_code=500, detail=f"Speech synthesis failed: {exc}") from exc
