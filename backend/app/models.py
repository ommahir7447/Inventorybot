"""The six MVP tables.

Rules:
- Money is stored in paise as integers, never floats.
- Stock is never edited directly: every change is a row in stock_movements.
- `aliases` uses JSON so the same schema runs on SQLite (dev) and Postgres.
"""

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Unit(str, enum.Enum):
    kg = "kg"
    g = "g"
    pcs = "pcs"
    L = "L"
    ml = "ml"


class OrderStatus(str, enum.Enum):
    draft = "draft"
    confirmed = "confirmed"
    packed = "packed"
    delivered = "delivered"
    cancelled = "cancelled"


class MovementReason(str, enum.Enum):
    sale = "sale"
    restock = "restock"
    correction = "correction"


class Direction(str, enum.Enum):
    inbound = "in"
    outbound = "out"


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list)
    unit: Mapped[Unit] = mapped_column(Enum(Unit, native_enum=False))
    price_paise: Mapped[int] = mapped_column(Integer)  # price per 1 `unit`
    stock_qty: Mapped[float] = mapped_column(Float, default=0)
    reorder_level: Mapped[float] = mapped_column(Float, default=0)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    wa_phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    orders: Mapped[list["Order"]] = relationship(back_populates="customer")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    raw_text: Mapped[str] = mapped_column(Text)
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, native_enum=False), default=OrderStatus.draft
    )
    total_paise: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    customer: Mapped[Customer] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    # Null means "couldn't match, ask the customer"
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"))
    parsed_name: Mapped[str] = mapped_column(String(200))
    qty: Mapped[float] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(10))
    line_paise: Mapped[int] = mapped_column(Integer, default=0)
    match_score: Mapped[float | None] = mapped_column(Float)

    order: Mapped[Order] = relationship(back_populates="items")
    product: Mapped[Product | None] = relationship()


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    change_qty: Mapped[float] = mapped_column(Float)
    reason: Mapped[MovementReason] = mapped_column(Enum(MovementReason, native_enum=False))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Unique: stops Meta's webhook retries from creating duplicate orders
    wa_message_id: Mapped[str] = mapped_column(String(128), unique=True)
    wa_phone: Mapped[str] = mapped_column(String(20), index=True)
    direction: Mapped[Direction] = mapped_column(Enum(Direction, native_enum=False))
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
