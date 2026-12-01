from pydantic import Field, PositiveFloat, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # Public https:// URL of the Core API. No default: set it explicitly.
    core_api_url: str
    drone_agent_key: SecretStr
    # This drone's id in Spotter, e.g. drn_01. Its video session decides where the video goes.
    drone_id: str
    # Defaults to the drone name set in the WildBridge app.
    drone_name: str = ""
    drone_model: str = ""

    # The phone or controller running WildBridge, on the same network as this machine.
    wildbridge_host: str
    wildbridge_http_port: int = 8080
    wildbridge_telemetry_port: int = 8081

    # Limits the adapter enforces on top of the backend's. A task outside them is rejected, never flown.
    max_speed_mps: PositiveFloat = 5.0
    max_altitude_m: float = Field(default=120.0, gt=0, le=120)
    max_distance_from_home_m: PositiveFloat = 500.0
    arrival_timeout_s: PositiveFloat = 300.0
