import asyncio
import json
from typing import Dict, List, Set
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException, status, Request, Query
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from database import engine, get_db, Base
from models import User, Order, Offer, OrderStatus
from schemas import (
    UserCreate, UserOut, Token, LoginRequest,
    OrderCreate, OrderOut, OfferCreate, OfferOut
)
from auth import (
    get_password_hash, authenticate_user, create_access_token,
    get_current_user, get_current_user_from_token, require_role
)

# ---------- SSE: простые очереди для уведомлений ----------
# user_id -> set of asyncio.Queue
passenger_queues: Dict[int, Set[asyncio.Queue]] = {}
driver_queues: Dict[int, Set[asyncio.Queue]] = {}
# общая очередь для всех водителей (новые/закрытые заказы)
all_drivers_queues: Set[asyncio.Queue] = set()


def add_queue(queues_dict: Dict[int, Set[asyncio.Queue]], user_id: int, q: asyncio.Queue):
    if user_id not in queues_dict:
        queues_dict[user_id] = set()
    queues_dict[user_id].add(q)


def remove_queue(queues_dict: Dict[int, Set[asyncio.Queue]], user_id: int, q: asyncio.Queue):
    if user_id in queues_dict:
        queues_dict[user_id].discard(q)
        if not queues_dict[user_id]:
            del queues_dict[user_id]


async def broadcast_to_user(queues_dict: Dict[int, Set[asyncio.Queue]], user_id: int, event: str, data: dict):
    if user_id in queues_dict:
        message = {"event": event, "data": data}
        dead = []
        for q in queues_dict[user_id]:
            try:
                await q.put(message)
            except Exception:
                dead.append(q)
        for q in dead:
            queues_dict[user_id].discard(q)


async def broadcast_to_all_drivers(event: str, data: dict):
    message = {"event": event, "data": data}
    dead = []
    for q in all_drivers_queues:
        try:
            await q.put(message)
        except Exception:
            dead.append(q)
    for q in dead:
        all_drivers_queues.discard(q)


# ---------- Lifespan ----------
@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Сервис заказа поездок", lifespan=lifespan)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# ---------- HTML страницы ----------
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@app.get("/passenger", response_class=HTMLResponse)
async def passenger_page(request: Request):
    return templates.TemplateResponse("passenger.html", {"request": request})


@app.get("/driver", response_class=HTMLResponse)
async def driver_page(request: Request):
    return templates.TemplateResponse("driver.html", {"request": request})


# ---------- Auth endpoints ----------
@app.post("/api/register", response_model=UserOut)
def register(user_data: UserCreate, db: Session = Depends(get_db)):
    if user_data.role not in ("passenger", "driver"):
        raise HTTPException(status_code=400, detail="Роль должна быть passenger или driver")

    existing = db.query(User).filter(User.username == user_data.username).first()
    if existing:
        raise HTTPException(status_code=400, detail="Пользователь уже существует")

    hashed = get_password_hash(user_data.password)
    user = User(
        username=user_data.username,
        password_hash=hashed,
        role=user_data.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/api/login", response_model=Token)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    user = authenticate_user(db, data.username, data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль",
        )
    token = create_access_token(data={"sub": user.username})
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role,
        "username": user.username,
    }


@app.get("/api/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


# ---------- Orders (passenger) ----------
@app.post("/api/orders", response_model=OrderOut)
async def create_order(
    order_data: OrderCreate,
    current_user: User = Depends(require_role("passenger")),
    db: Session = Depends(get_db),
):
    order = Order(
        passenger_id=current_user.id,
        from_location=order_data.from_location,
        to_location=order_data.to_location,
        price=order_data.price,
        status=OrderStatus.open.value,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    # Уведомляем всех водителей о новом заказе
    order_dict = {
        "id": order.id,
        "from_location": order.from_location,
        "to_location": order.to_location,
        "price": order.price,
        "status": order.status,
        "passenger_username": current_user.username,
        "created_at": order.created_at.isoformat(),
    }
    await broadcast_to_all_drivers("new_order", order_dict)

    return _order_to_out(order, current_user.username)


@app.get("/api/orders/my", response_model=List[OrderOut])
def my_orders(
    current_user: User = Depends(require_role("passenger")),
    db: Session = Depends(get_db),
):
    orders = (
        db.query(Order)
        .filter(Order.passenger_id == current_user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    result = []
    for o in orders:
        offers_out = []
        for off in o.offers:
            driver = db.query(User).filter(User.id == off.driver_id).first()
            offers_out.append(
                OfferOut(
                    id=off.id,
                    order_id=off.order_id,
                    driver_id=off.driver_id,
                    driver_username=driver.username if driver else None,
                    price=off.price,
                    eta_minutes=off.eta_minutes,
                    created_at=off.created_at,
                )
            )
        result.append(
            OrderOut(
                id=o.id,
                passenger_id=o.passenger_id,
                passenger_username=current_user.username,
                from_location=o.from_location,
                to_location=o.to_location,
                price=o.price,
                status=o.status,
                created_at=o.created_at,
                selected_offer_id=o.selected_offer_id,
                offers=offers_out,
            )
        )
    return result


@app.post("/api/orders/{order_id}/cancel")
async def cancel_order(
    order_id: int,
    current_user: User = Depends(require_role("passenger")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.passenger_id != current_user.id:
        raise HTTPException(status_code=403, detail="Это не ваш заказ")
    if order.status != OrderStatus.open.value:
        raise HTTPException(status_code=400, detail="Можно отменить только открытый заказ")

    order.status = OrderStatus.cancelled.value
    db.commit()

    # Уведомляем водителей, что заказ закрыт
    await broadcast_to_all_drivers("order_closed", {"order_id": order_id, "status": "cancelled"})

    # Уведомляем водителей, которые откликались
    for off in order.offers:
        await broadcast_to_user(
            driver_queues, off.driver_id, "order_closed",
            {"order_id": order_id, "status": "cancelled"}
        )

    return {"message": "Заказ отменён"}


@app.post("/api/orders/{order_id}/select/{offer_id}")
async def select_offer(
    order_id: int,
    offer_id: int,
    current_user: User = Depends(require_role("passenger")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.passenger_id != current_user.id:
        raise HTTPException(status_code=403, detail="Это не ваш заказ")
    if order.status != OrderStatus.open.value:
        raise HTTPException(status_code=400, detail="Заказ уже не открыт")

    offer = db.query(Offer).filter(Offer.id == offer_id, Offer.order_id == order_id).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Отклик не найден")

    order.status = OrderStatus.accepted.value
    order.selected_offer_id = offer.id
    db.commit()

    # Уведомляем выбранного водителя
    await broadcast_to_user(
        driver_queues, offer.driver_id, "offer_selected",
        {
            "order_id": order_id,
            "offer_id": offer_id,
            "from_location": order.from_location,
            "to_location": order.to_location,
            "price": offer.price,
        }
    )

    # Уведомляем остальных водителей, что заказ занят
    for off in order.offers:
        if off.id != offer_id:
            await broadcast_to_user(
                driver_queues, off.driver_id, "order_taken",
                {"order_id": order_id}
            )

    await broadcast_to_all_drivers("order_closed", {"order_id": order_id, "status": "accepted"})

    return {"message": "Отклик выбран", "order_id": order_id, "offer_id": offer_id}


# ---------- Offers (driver) ----------
@app.get("/api/orders/open", response_model=List[OrderOut])
def open_orders(
    current_user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    orders = (
        db.query(Order)
        .filter(Order.status == OrderStatus.open.value)
        .order_by(Order.created_at.desc())
        .all()
    )
    result = []
    for o in orders:
        passenger = db.query(User).filter(User.id == o.passenger_id).first()
        # Проверяем, откликался ли уже этот водитель
        already = any(off.driver_id == current_user.id for off in o.offers)
        offers_out = []
        for off in o.offers:
            if off.driver_id == current_user.id:
                driver = db.query(User).filter(User.id == off.driver_id).first()
                offers_out.append(
                    OfferOut(
                        id=off.id,
                        order_id=off.order_id,
                        driver_id=off.driver_id,
                        driver_username=driver.username if driver else None,
                        price=off.price,
                        eta_minutes=off.eta_minutes,
                        created_at=off.created_at,
                    )
                )
        result.append(
            OrderOut(
                id=o.id,
                passenger_id=o.passenger_id,
                passenger_username=passenger.username if passenger else None,
                from_location=o.from_location,
                to_location=o.to_location,
                price=o.price,
                status=o.status,
                created_at=o.created_at,
                selected_offer_id=o.selected_offer_id,
                offers=offers_out,
            )
        )
    return result


@app.post("/api/orders/{order_id}/offer", response_model=OfferOut)
async def create_offer(
    order_id: int,
    offer_data: OfferCreate,
    current_user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.status != OrderStatus.open.value:
        raise HTTPException(status_code=400, detail="Заказ уже не открыт")

    # Один отклик от одного водителя
    existing = (
        db.query(Offer)
        .filter(Offer.order_id == order_id, Offer.driver_id == current_user.id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Вы уже откликнулись на этот заказ")

    offer = Offer(
        order_id=order_id,
        driver_id=current_user.id,
        price=offer_data.price,
        eta_minutes=offer_data.eta_minutes,
    )
    db.add(offer)
    db.commit()
    db.refresh(offer)

    # Уведомляем пассажира о новом отклике
    offer_dict = {
        "id": offer.id,
        "order_id": offer.order_id,
        "driver_id": offer.driver_id,
        "driver_username": current_user.username,
        "price": offer.price,
        "eta_minutes": offer.eta_minutes,
        "created_at": offer.created_at.isoformat(),
    }
    await broadcast_to_user(
        passenger_queues, order.passenger_id, "new_offer", offer_dict
    )

    return OfferOut(
        id=offer.id,
        order_id=offer.order_id,
        driver_id=offer.driver_id,
        driver_username=current_user.username,
        price=offer.price,
        eta_minutes=offer.eta_minutes,
        created_at=offer.created_at,
    )


@app.post("/api/orders/{order_id}/complete")
async def complete_order(
    order_id: int,
    current_user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.status != OrderStatus.accepted.value:
        raise HTTPException(status_code=400, detail="Заказ не в статусе accepted")

    # Проверяем, что выбран именно этот водитель
    if not order.selected_offer_id:
        raise HTTPException(status_code=400, detail="Нет выбранного отклика")

    selected = db.query(Offer).filter(Offer.id == order.selected_offer_id).first()
    if not selected or selected.driver_id != current_user.id:
        raise HTTPException(status_code=403, detail="Вы не являетесь выбранным водителем")

    order.status = OrderStatus.completed.value
    db.commit()

    # Уведомляем пассажира
    await broadcast_to_user(
        passenger_queues, order.passenger_id, "order_completed",
        {"order_id": order_id}
    )

    return {"message": "Поездка завершена"}


# ---------- SSE endpoints ----------
@app.get("/api/sse/passenger")
async def sse_passenger(
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    user = get_current_user_from_token(token, db)
    if user.role != "passenger":
        raise HTTPException(status_code=403, detail="Только для пассажиров")

    queue: asyncio.Queue = asyncio.Queue()
    add_queue(passenger_queues, user.id, queue)

    async def event_generator():
        try:
            # Отправляем hello
            yield {"event": "connected", "data": json.dumps({"message": "connected"})}
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield {
                        "event": message["event"],
                        "data": json.dumps(message["data"], default=str),
                    }
                except asyncio.TimeoutError:
                    # keep-alive
                    yield {"event": "ping", "data": "{}"}
        except asyncio.CancelledError:
            pass
        finally:
            remove_queue(passenger_queues, user.id, queue)

    return EventSourceResponse(event_generator())


@app.get("/api/sse/driver")
async def sse_driver(
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    user = get_current_user_from_token(token, db)
    if user.role != "driver":
        raise HTTPException(status_code=403, detail="Только для водителей")

    queue: asyncio.Queue = asyncio.Queue()
    add_queue(driver_queues, user.id, queue)
    all_drivers_queues.add(queue)

    async def event_generator():
        try:
            yield {"event": "connected", "data": json.dumps({"message": "connected"})}
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield {
                        "event": message["event"],
                        "data": json.dumps(message["data"], default=str),
                    }
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
        except asyncio.CancelledError:
            pass
        finally:
            remove_queue(driver_queues, user.id, queue)
            all_drivers_queues.discard(queue)

    return EventSourceResponse(event_generator())


# ---------- Helpers ----------
def _order_to_out(order: Order, passenger_username: str = None) -> OrderOut:
    return OrderOut(
        id=order.id,
        passenger_id=order.passenger_id,
        passenger_username=passenger_username,
        from_location=order.from_location,
        to_location=order.to_location,
        price=order.price,
        status=order.status,
        created_at=order.created_at,
        selected_offer_id=order.selected_offer_id,
        offers=[],
    )
