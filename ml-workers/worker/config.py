from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # RTSP URL, or a file path for eval.
    video_source_url: str = "rtsp://localhost:8554/drone1"
    video_session_id: str = "drone1"
    core_api_url: str = "http://localhost:8000"
    worker_api_key: SecretStr
    # cpu, mps or a CUDA index.
    device: str = "cpu"
    frame_stride: PositiveInt = 3
    alert_log: str = ""
