from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime, Enum
from sqlalchemy.orm import relationship
from datetime import datetime
import enum

from database import Base


class Role(str, enum.Enum):
    passenger = "passenger"
    driver = "driver"


class OrderStatus(str, enum.Enum):
    open = "open"
    accepted = "accepted"
    completed = "completed"
    cancelled = "cancelled"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)  # passenger or driver

    orders = relationship("Order", back_populates="passenger")
    offers = relationship("Offer", back_populates="driver")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    passenger_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    from_location = Column(String, nullable=False)
    to_location = Column(String, nullable=False)
    price = Column(Float, nullable=False)
    status = Column(String, default=OrderStatus.open.value, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    selected_offer_id = Column(Integer, ForeignKey("offers.id"), nullable=True)

    passenger = relationship("User", back_populates="orders")
    offers = relationship(
        "Offer",
        back_populates="order",
        foreign_keys="Offer.order_id",
        cascade="all, delete-orphan",
    )


class Offer(Base):
    __tablename__ = "offers"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    driver_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    price = Column(Float, nullable=False)
    eta_minutes = Column(Integer, nullable=False)  # время подачи в минутах
    created_at = Column(DateTime, default=datetime.utcnow)

    order = relationship("Order", back_populates="offers", foreign_keys=[order_id])
    driver = relationship("User", back_populates="offers")
