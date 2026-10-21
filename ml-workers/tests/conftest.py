import httpx
import pytest

from worker import main, publisher


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(publisher.time, "sleep", lambda _: None)
    monkeypatch.setattr(main.time, "sleep", lambda _: None)


def fake_api(*responses):
    """An httpx client whose Nth request gets responses[N]: a status code, or an exception to raise."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        response = responses[len(requests) - 1]
        if isinstance(response, Exception):
            raise response
        return httpx.Response(response, json={"event_id": "evt", "drone_id": "drn", "zones": []})

    return httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler)), requests
