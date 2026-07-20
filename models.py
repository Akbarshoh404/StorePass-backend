import datetime
import enum

from sqlalchemy import Boolean, Column, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from database import Base


class UserRole(str, enum.Enum):
    admin = "admin"
    customer = "customer"


class TransactionStatus(str, enum.Enum):
    pending = "pending"
    claimed = "claimed"


class User(Base):
    """Admin and customer accounts. Shops authenticate separately — see Shop below,
    which has its own contact/password rather than being a User row, since a shop
    is a business account, not a person."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    contact = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    has_password = Column(Boolean, default=True, nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    wallets = relationship("Wallet", back_populates="customer")
    transactions = relationship("Transaction", back_populates="customer")
    reviews = relationship("Review", back_populates="customer")


class Shop(Base):
    __tablename__ = "shops"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    contact = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    description = Column(Text, default="", nullable=False)
    logo_url = Column(String, nullable=True)
    address = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    hours = Column(String, nullable=True)
    cashback_rate = Column(Float, default=0.01, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    has_password = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    wallets = relationship("Wallet", back_populates="shop")
    transactions = relationship("Transaction", back_populates="shop")
    reviews = relationship("Review", back_populates="shop")


class Wallet(Base):
    """One row per customer-shop pair. Created lazily the first time a customer
    claims a transaction at a shop they haven't earned cashback from before."""

    __tablename__ = "wallets"
    __table_args__ = (UniqueConstraint("customer_id", "shop_id", name="uq_wallet_customer_shop"),)

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    shop_id = Column(Integer, ForeignKey("shops.id"), nullable=False, index=True)
    balance = Column(Float, default=0.0, nullable=False)

    customer = relationship("User", back_populates="wallets")
    shop = relationship("Shop", back_populates="wallets")


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(Integer, ForeignKey("shops.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    amount = Column(Float, nullable=False)
    cashback_amount = Column(Float, nullable=False)
    qr_token = Column(String, unique=True, index=True, nullable=False)
    status = Column(Enum(TransactionStatus), default=TransactionStatus.pending, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    claimed_at = Column(DateTime, nullable=True)

    shop = relationship("Shop", back_populates="transactions")
    customer = relationship("User", back_populates="transactions")
    review = relationship("Review", back_populates="transaction", uselist=False)


class Review(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(Integer, ForeignKey("shops.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), unique=True, nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    shop = relationship("Shop", back_populates="reviews")
    customer = relationship("User", back_populates="reviews")
    transaction = relationship("Transaction", back_populates="review")


class PasswordResetToken(Base):
    """A single-use, time-limited token for the forgot/reset-password flow.
    Kept as its own table (rather than columns on User/Shop) since a principal
    is either a User or a Shop — mirrors how session principals are modeled."""

    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String, nullable=False)  # "user" or "shop"
    principal_id = Column(Integer, nullable=False, index=True)
    token = Column(String, unique=True, index=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
