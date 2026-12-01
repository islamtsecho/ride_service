from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=4)
    role: str  # passenger или driver


class UserOut(BaseModel):
    id: int
    username: str
    role: str

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    token_type: str
    role: str
    username: str


class LoginRequest(BaseModel):
    username: str
    password: str


class OrderCreate(BaseModel):
    from_location: str = Field(..., min_length=1)
    to_location: str = Field(..., min_length=1)
    price: float = Field(..., gt=0)


class OfferCreate(BaseModel):
    price: float = Field(..., gt=0)
    eta_minutes: int = Field(..., gt=0)


class OfferOut(BaseModel):
    id: int
    order_id: int
    driver_id: int
    driver_username: Optional[str] = None
    price: float
    eta_minutes: int
    created_at: datetime

    class Config:
        from_attributes = True


class OrderOut(BaseModel):
    id: int
    passenger_id: int
    passenger_username: Optional[str] = None
    from_location: str
    to_location: str
    price: float
    status: str
    created_at: datetime
    selected_offer_id: Optional[int] = None
    offers: List[OfferOut] = []

    class Config:
        from_attributes = True
