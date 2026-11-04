"""Private S3-compatible snapshot bucket. Only the API reads and writes it; clients get snapshots through the API."""

import re
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import Settings, get_settings

_KEY_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class SnapshotNotFound(LookupError):
    pass


def snapshot_key(event_id: str, video_session_id: str, detection_id: str) -> str:
    """Object key for a detection's snapshot. Parts are validated so worker-supplied IDs can't escape the prefix."""
    for part in (event_id, video_session_id, detection_id):
        if not _KEY_PART.fullmatch(part):
            raise ValueError(f"unsafe object key part: {part!r}")
    return f"snapshots/{event_id}/{video_session_id}/{detection_id}.jpg"


def site_map_key(event_id: str, video_session_id: str) -> str:
    """Object key for a video session's site map image."""
    for part in (event_id, video_session_id):
        if not _KEY_PART.fullmatch(part):
            raise ValueError(f"unsafe object key part: {part!r}")
    return f"site-maps/{event_id}/{video_session_id}.jpg"


class SnapshotStore:
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "SnapshotStore":
        settings = settings or get_settings()
        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id.get_secret_value() if settings.s3_access_key_id else None,
            aws_secret_access_key=(
                settings.s3_secret_access_key.get_secret_value() if settings.s3_secret_access_key else None
            ),
            # Path-style works on SeaweedFS, MinIO, Supabase Storage and AWS alike.
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3, "mode": "standard"}),
        )
        return cls(client, settings.s3_bucket)

    def ensure_bucket(self) -> bool:
        """Create the bucket if missing. Returns True if it was created."""
        try:
            self._client.head_bucket(Bucket=self.bucket)
            return False
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("404", "NoSuchBucket", "NotFound"):
                raise
        region = self._client.meta.region_name
        kwargs: dict[str, Any] = {"Bucket": self.bucket}
        if region and region != "us-east-1":
            kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
        self._client.create_bucket(**kwargs)
        return True

    def put_snapshot(self, key: str, data: bytes, content_type: str = "image/jpeg") -> str:
        self._client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        return key

    def get_snapshot(self, key: str) -> tuple[bytes, str]:
        """Returns (bytes, content type)."""
        try:
            obj = self._client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as e:
            if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                raise SnapshotNotFound(key) from e
            raise
        return obj["Body"].read(), obj.get("ContentType", "application/octet-stream")
