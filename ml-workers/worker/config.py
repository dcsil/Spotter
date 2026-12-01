from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # RTSP URL, or a file path for eval. No default: set it explicitly.
    video_source_url: str
    video_session_id: str = "drone1"
    # Public https:// URL of the deployed Core API. No default: set it explicitly.
    core_api_url: str
    worker_api_key: SecretStr
    # cpu, mps or a CUDA index.
    device: str = "cpu"
    frame_stride: PositiveInt = 3
    # yolo11n.pt for side-on views; the DroneCrowd fine-tune for straight-down crowds.
    model_path: str = "yolo11n.pt"
    imgsz: PositiveInt = 1280
    alert_log: str = ""
    # Place alerts on the ground from the drone's pose. Unset: on for streams, off for files. Set it to false when
    # a clip is replayed through MediaMTX (docker compose's replay service): that stream isn't what the drone sees.
    use_drone_pose: bool | None = None
    # Eval only: worker/zones/<clip>.json, time-segmented pixel zones that replace the API polygons.
    zones_file: str = ""
