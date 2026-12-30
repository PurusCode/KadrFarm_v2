from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


def _project_root() -> Path:
    # src/kadrfarm/config.py -> src/kadrfarm -> src -> project_root
    p = Path(__file__).resolve()
    candidate = p.parents[2]
    if (candidate / "pyproject.toml").is_file():
        return candidate
    return Path.cwd()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    # LLM
    llm_primary_base_url: str
    llm_primary_api_key: str = ""
    llm_primary_model: str
    llm_script_model: str = ""
    llm_critic_model: str = ""
    llm_visual_model: str = ""
    anthropic_base_url: str = "https://api.teamorouter.com"
    anthropic_api_key: str = ""
    kadr_sketch: int = 0
    kadr_peeps: int = 0
    kadr_undraw: int = 0
    kadr_visual_qa: int = 0
    kadr_visual_max_rounds: int = 2
    kadr_design_qa: int = 1
    kadr_design_strict: int = 0
    kadr_geometry_qa: int = 1
    kadr_geometry_strict: int = 0
    kadr_numeric_strict: int = 1
    llm_secondary_base_url: str = "http://localhost:11434/v1"
    llm_secondary_api_key: str = "ollama"
    llm_secondary_model: str = "qwen2.5:14b-instruct"
    llm_primary_timeout_seconds: int = 1800
    llm_secondary_timeout_seconds: int = 900
    semantic_visual_planner_provider: str = "primary"
    director_critic_provider: str = "primary"
    kadr_strict_critic: int = 0
    kadr_llm_json_mode: str = "object"

    # TTS
    tts_engine: str = "kokoro"
    tts_language: str = "ru"
    tts_speaker: str = "dima"
    tts_speed: float = 1.0
    kokoro_threads: int = 2
    kokoro_runtime_dir: str = ".kokoro-venv"
    kokoro_voice: str = "dima"

    # Audio
    kadr_music_dir: str = "data/audio/music"
    kadr_sfx_dir: str = "data/audio/sfx"
    kadr_audio_cache: str = "data/audio/.cache"
    kadr_music_level: float = 0.16
    kadr_duck_depth: float = 0.75

    # Video
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    video_width: int = 1920
    video_height: int = 1080
    video_fps: int = 25
    video_bitrate: str = "4500k"
    video_gop: int = 50

    # HyperFrames
    hyperframes_cmd: str = "npx --yes hyperframes"
    hyperframes_format: str = "mp4"
    kadr_db_path: str = "_data/kadrfarm.db"
    youtube_api_key: str = ""
    youtube_api_key_2: str = ""
    youtube_region: str = "RU"
    
    # --- Filesystem (для kokoro_engine.py) ---
    @property
    def root(self) -> Path:
        return _project_root()

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def db_path(self) -> Path:
        p = Path(self.kadr_db_path)
        if not p.is_absolute():
            p = self.root / p
        return p
    
    def music_dir_path(self) -> Path:
        return Path(self.kadr_music_dir)

    def sfx_dir_path(self) -> Path:
        return Path(self.kadr_sfx_dir)

    def audio_cache_path(self) -> Path:
        return Path(self.kadr_audio_cache)


@lru_cache
def get_settings() -> Settings:
    return Settings()