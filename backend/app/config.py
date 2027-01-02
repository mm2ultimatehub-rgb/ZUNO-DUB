from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore", case_sensitive=False)

    data_dir: Path = Path("./data")
    redis_url: str = "redis://localhost:6379/0"
    max_upload_mb: int = 2048
    cors_origins: str = "http://localhost:5173"
    source_language: str = "en"
    target_language: str = "tr"

    asr_model: str = "medium"
    hf_token: str | None = None
    enable_diarization: bool = False
    enable_demucs: bool = True
    xtts_model_name: str = "tts_models/multilingual/multi-dataset/xtts_v2"
    coqui_tos_agreed: bool = False
    translation_model: str = "Helsinki-NLP/opus-mt-tc-big-en-tr"
    # Maximum speaking-tempo increase when fitting Turkish lines to the source timeline.
    # The worker clamps this to 1.0-1.5 so an env typo cannot make speech unintelligible.
    max_tts_speed: float = 1.2
    # Optional isolated service keeps Chatterbox dependencies away from the WhisperX/XTTS worker.
    tts_provider: str = "xtts"
    chatterbox_url: str = "http://chatterbox:8010"
    chatterbox_exaggeration: float = 0.5
    chatterbox_cfg_weight: float = 0.5
    # Optional Apache-2.0 Turkish-capable reference voice model.
    voxcpm_model_name: str = "openbmb/VoxCPM2"
    voxcpm_cfg_value: float = 2.0
    voxcpm_inference_timesteps: int = 10
    rq_job_timeout_seconds: int = 14400

    @property
    def database_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'zuno-dub.sqlite3').as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "work").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "outputs").mkdir(parents=True, exist_ok=True)
    return settings


settings = get_settings()
