import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy import create_engine

import database

os.chdir(Path(__file__).resolve().parent.parent)

db_path = Path(tempfile.mkdtemp()) / "test.db"
database.engine = create_engine(
    f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
)
database.SessionLocal.configure(bind=database.engine)

from main import app


@pytest.fixture(scope="session")
def server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1)
    uvicorn_server = uvicorn.Server(config)
    thread = threading.Thread(
        target=uvicorn_server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    while not uvicorn_server.started:
        if not thread.is_alive():
            raise RuntimeError("Сервер не запустился")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    uvicorn_server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(autouse=True)
def clean_db():
    database.Base.metadata.drop_all(bind=database.engine)
    database.Base.metadata.create_all(bind=database.engine)


@pytest.fixture
def client(server):
    with httpx.Client(base_url=server, timeout=5, trust_env=False) as client:
        yield client


@pytest.fixture
def db():
    session = database.SessionLocal()
    yield session
    session.close()


def create_user(client, username, role):
    client.post(
        "/api/register",
        json={"username": username, "password": "1234", "role": role},
    )
    response = client.post(
        "/api/login", json={"username": username, "password": "1234"}
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def passenger(client):
    return create_user(client, "passenger1", "passenger")


@pytest.fixture
def driver(client):
    return create_user(client, "driver1", "driver")


@pytest.fixture
def second_driver(client):
    return create_user(client, "driver2", "driver")


@pytest.fixture
def order_id(client, passenger):
    response = client.post(
        "/api/orders",
        headers=passenger,
        json={"from_location": "Вокзал", "to_location": "Аэропорт", "price": 500},
    )
    return response.json()["id"]
