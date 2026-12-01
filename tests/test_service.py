from models import Offer, Order, User
from tests.helpers import driver_stream, read_event

ORDER = {"from_location": "Вокзал", "to_location": "Аэропорт", "price": 500}
OFFER = {"price": 550, "eta_minutes": 7}


def test_register_passenger_and_driver(client, db):
    for username, role in [("passenger1", "passenger"), ("driver1", "driver")]:
        response = client.post(
            "/api/register",
            json={"username": username, "password": "1234", "role": role},
        )
        assert response.status_code == 200
        assert response.json()["role"] == role

    assert db.query(User).count() == 2


def test_login_with_correct_and_wrong_password(client):
    client.post(
        "/api/register",
        json={"username": "passenger1", "password": "1234", "role": "passenger"},
    )

    response = client.post(
        "/api/login", json={"username": "passenger1", "password": "1234"}
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    assert len(token.split(".")) == 3

    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["username"] == "passenger1"

    response = client.post(
        "/api/login", json={"username": "passenger1", "password": "wrong"}
    )
    assert response.status_code == 401


def test_passenger_creates_order(client, db, passenger):
    response = client.post("/api/orders", headers=passenger, json=ORDER)
    assert response.status_code == 200

    order = db.get(Order, response.json()["id"])
    assert order.from_location == "Вокзал"
    assert order.to_location == "Аэропорт"
    assert order.price == 500
    assert order.status == "open"


def test_driver_cannot_create_order(client, db, driver):
    response = client.post("/api/orders", headers=driver, json=ORDER)
    assert response.status_code == 403
    assert db.query(Order).count() == 0


def test_driver_creates_offer(client, db, driver, order_id):
    response = client.post(f"/api/orders/{order_id}/offer", headers=driver, json=OFFER)
    assert response.status_code == 200

    offer = db.get(Offer, response.json()["id"])
    assert offer.order_id == order_id
    assert offer.price == 550
    assert offer.eta_minutes == 7


def test_driver_cannot_offer_twice(client, db, driver, order_id):
    url = f"/api/orders/{order_id}/offer"
    assert client.post(url, headers=driver, json=OFFER).status_code == 200

    response = client.post(url, headers=driver, json=OFFER)
    assert response.status_code == 400
    assert db.query(Offer).count() == 1


def test_passenger_cannot_create_offer(client, db, passenger, order_id):
    response = client.post(
        f"/api/orders/{order_id}/offer", headers=passenger, json=OFFER
    )
    assert response.status_code == 403
    assert db.query(Offer).count() == 0


def test_driver_gets_new_order_by_sse(client, passenger, driver):
    with driver_stream(client, driver) as lines:
        response = client.post("/api/orders", headers=passenger, json=ORDER)

        event, data = read_event(lines)
        assert event == "new_order"
        assert data["id"] == response.json()["id"]
        assert data["from_location"] == "Вокзал"


def test_passenger_selects_driver(
    client, db, passenger, driver, second_driver, order_id
):
    url = f"/api/orders/{order_id}/offer"
    offer_id = client.post(url, headers=driver, json=OFFER).json()["id"]
    client.post(url, headers=second_driver, json=OFFER)

    response = client.post(
        f"/api/orders/{order_id}/select/{offer_id}", headers=passenger
    )
    assert response.status_code == 200

    order = db.get(Order, order_id)
    assert order.status == "accepted"
    assert order.selected_offer_id == offer_id


def test_other_drivers_get_order_taken_by_sse(
    client, passenger, driver, second_driver, order_id
):
    url = f"/api/orders/{order_id}/offer"
    offer_id = client.post(url, headers=driver, json=OFFER).json()["id"]
    client.post(url, headers=second_driver, json=OFFER)

    with driver_stream(client, second_driver) as lines:
        client.post(f"/api/orders/{order_id}/select/{offer_id}", headers=passenger)

        assert read_event(lines) == ("order_taken", {"order_id": order_id})
        assert read_event(lines) == (
            "order_closed",
            {"order_id": order_id, "status": "accepted"},
        )


def test_passenger_cancels_order(client, db, passenger, driver, order_id):
    response = client.post(f"/api/orders/{order_id}/cancel", headers=passenger)
    assert response.status_code == 200
    assert db.get(Order, order_id).status == "cancelled"

    response = client.post(f"/api/orders/{order_id}/offer", headers=driver, json=OFFER)
    assert response.status_code == 400
    assert db.query(Offer).count() == 0
