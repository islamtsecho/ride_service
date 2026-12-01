import json
from contextlib import contextmanager


def read_event(lines):
    event = None
    for line in lines:
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event != "ping":
            return event, json.loads(line.split(":", 1)[1])


@contextmanager
def driver_stream(client, headers):
    token = headers["Authorization"].split()[1]
    with client.stream("GET", "/api/sse/driver", params={"token": token}) as response:
        assert response.status_code == 200
        lines = response.iter_lines()
        assert read_event(lines)[0] == "connected"
        yield lines
