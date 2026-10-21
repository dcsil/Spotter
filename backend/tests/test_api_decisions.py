import pytest

from tests.test_api_ingest import report


@pytest.fixture
def incident_id(api):
    return report(api).json()["incident_id"]


def test_dispatch_records_who_and_when(api, auth, incident_id):
    r = api.post(f"/v1/incidents/{incident_id}/dispatch", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "dispatched"
    assert body["decided_by"] == "00000000-0000-4000-8000-000000000001"
    assert body["decided_at"] is not None
    assert api.get("/v1/incidents?status=new", headers=auth).json() == []


def test_dismiss_with_reason(api, auth, incident_id):
    body = api.post(
        f"/v1/incidents/{incident_id}/dismiss", headers=auth, json={"reason": "  staff at sideline "}
    ).json()
    assert body["status"] == "dismissed"
    assert body["dismiss_reason"] == "staff at sideline"


def test_dismiss_blank_reason_is_none(api, auth, incident_id):
    assert (
        api.post(f"/v1/incidents/{incident_id}/dismiss", headers=auth, json={"reason": "  "}).json()["dismiss_reason"]
        is None
    )


@pytest.mark.parametrize("second", ["dispatch", "dismiss"])
def test_decision_is_final(api, auth, incident_id, second):
    api.post(f"/v1/incidents/{incident_id}/dispatch", headers=auth)
    assert api.post(f"/v1/incidents/{incident_id}/{second}", headers=auth, json={}).status_code == 409


def test_decisions_need_login(api, incident_id):
    assert api.post(f"/v1/incidents/{incident_id}/dispatch").status_code == 401
    assert api.post(f"/v1/incidents/{incident_id}/dispatch", headers={"X-Worker-Key": "worker-key"}).status_code == 401


def test_unknown_incident(api, auth):
    assert api.post("/v1/incidents/00000000-0000-0000-0000-000000000000/dispatch", headers=auth).status_code == 404


def test_reason_too_long(api, auth, incident_id):
    assert api.post(f"/v1/incidents/{incident_id}/dismiss", headers=auth, json={"reason": "x" * 501}).status_code == 422


def test_seen_is_set_once(api, auth, incident_id):
    first = api.post(f"/v1/incidents/{incident_id}/seen", headers=auth).json()["first_seen_at"]
    assert first is not None
    assert api.post(f"/v1/incidents/{incident_id}/seen", headers=auth).json()["first_seen_at"] == first


def test_dismiss_without_body(api, auth, incident_id):
    r = api.post(f"/v1/incidents/{incident_id}/dismiss", headers=auth)
    assert r.status_code == 200
    assert r.json()["dismiss_reason"] is None


def test_dispatch_has_no_reason(api, auth, incident_id):
    assert api.post(f"/v1/incidents/{incident_id}/dispatch", headers=auth).json()["dismiss_reason"] is None


@pytest.mark.parametrize("action", ["seen", "dismiss"])
def test_other_actions_need_login(api, incident_id, action):
    assert api.post(f"/v1/incidents/{incident_id}/{action}").status_code == 401
    assert api.post(f"/v1/incidents/{incident_id}/{action}", headers={"X-Worker-Key": "worker-key"}).status_code == 401


def test_seen_unknown_incident(api, auth):
    assert api.post("/v1/incidents/00000000-0000-0000-0000-000000000000/seen", headers=auth).status_code == 404
