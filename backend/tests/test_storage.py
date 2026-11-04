import boto3
import pytest
from moto import mock_aws

from app.storage import SnapshotNotFound, SnapshotStore, site_map_key, snapshot_key


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        yield SnapshotStore(boto3.client("s3", region_name="us-east-1"), "spotter-test")


def test_snapshot_key_layout():
    assert snapshot_key("evt_demo1", "drone1", "det_905") == "snapshots/evt_demo1/drone1/det_905.jpg"


@pytest.mark.parametrize("bad", ["../etc", "a/b", "", ".hidden", "x" * 200, "det 1"])
def test_snapshot_key_rejects_unsafe_parts(bad):
    with pytest.raises(ValueError, match="unsafe"):
        snapshot_key("evt_demo1", "drone1", bad)


def test_site_map_key_layout():
    assert site_map_key("evt_demo1", "drone1") == "site-maps/evt_demo1/drone1.jpg"


@pytest.mark.parametrize("bad", ["../etc", "a/b", "", ".hidden"])
def test_site_map_key_rejects_unsafe_parts(bad):
    with pytest.raises(ValueError, match="unsafe"):
        site_map_key("evt_demo1", bad)


def test_ensure_bucket_is_idempotent(store):
    assert store.ensure_bucket() is True
    assert store.ensure_bucket() is False


def test_snapshot_round_trip(store):
    store.ensure_bucket()
    key = snapshot_key("evt_demo1", "drone1", "det_1")

    assert store.put_snapshot(key, b"\xff\xd8jpeg") == key
    assert store.get_snapshot(key) == (b"\xff\xd8jpeg", "image/jpeg")


def test_missing_snapshot_raises(store):
    store.ensure_bucket()
    with pytest.raises(SnapshotNotFound):
        store.get_snapshot("snapshots/nope.jpg")


def test_bucket_outside_us_east_1(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        store = SnapshotStore(boto3.client("s3", region_name="ca-central-1"), "spotter-test")
        assert store.ensure_bucket() is True
