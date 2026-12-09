from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    # fresh db file for every test
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def create_event(client, capacity=2):
    response = client.post(
        "/events", json={"name": "Tech Meetup", "date": "2026-12-20", "capacity": capacity}
    )
    assert response.status_code == 201
    return response.json()["id"]


def register(client, event_id, email, name="Ali"):
    return client.post(
        f"/events/{event_id}/registrations", json={"name": name, "email": email}
    )


def test_create_event(client):
    response = client.post(
        "/events", json={"name": "Tech Meetup", "date": "2026-12-20", "capacity": 50}
    )
    assert response.status_code == 201
    assert response.json() == {
        "id": 1, "name": "Tech Meetup", "date": "2026-12-20", "capacity": 50
    }


@pytest.mark.parametrize(
    "body",
    [
        {"name": "X", "date": "2026-12-20", "capacity": 0},
        {"name": "X", "date": "2026-12-20", "capacity": -5},
        {"name": "X", "date": "not-a-date", "capacity": 10},
        {"name": "", "date": "2026-12-20", "capacity": 10},
        {"date": "2026-12-20", "capacity": 10},
    ],
)
def test_create_event_invalid(client, body):
    response = client.post("/events", json=body)
    assert response.status_code == 422
    assert "error" in response.json()


def test_register_and_get_event(client):
    event_id = create_event(client, capacity=3)
    assert register(client, event_id, "ali@mail.com").status_code == 201

    response = client.get(f"/events/{event_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["registered_count"] == 1
    assert data["available_spots"] == 2


def test_event_full(client):
    event_id = create_event(client, capacity=1)
    assert register(client, event_id, "a@mail.com").status_code == 201
    response = register(client, event_id, "b@mail.com")
    assert response.status_code == 409
    assert "full" in response.json()["error"]


def test_duplicate_email(client):
    event_id = create_event(client, capacity=5)
    assert register(client, event_id, "ali@mail.com").status_code == 201
    response = register(client, event_id, "ALI@mail.com")  # case shouldn't matter
    assert response.status_code == 409
    assert "already registered" in response.json()["error"]


def test_same_email_different_events(client):
    first = create_event(client)
    second = create_event(client)
    assert register(client, first, "ali@mail.com").status_code == 201
    assert register(client, second, "ali@mail.com").status_code == 201


def test_event_not_found(client):
    assert register(client, 999, "ali@mail.com").status_code == 404
    assert client.get("/events/999").status_code == 404


def test_invalid_email(client):
    event_id = create_event(client)
    assert register(client, event_id, "not-an-email").status_code == 422


def test_last_spot_race_condition(client):
    # 20 people hit a 1-seat event at the same time, only one should get in
    event_id = create_event(client, capacity=1)

    with ThreadPoolExecutor(max_workers=20) as pool:
        responses = list(
            pool.map(lambda i: register(client, event_id, f"user{i}@mail.com"), range(20))
        )

    codes = [r.status_code for r in responses]
    assert codes.count(201) == 1
    assert codes.count(409) == 19
    assert client.get(f"/events/{event_id}").json()["registered_count"] == 1
