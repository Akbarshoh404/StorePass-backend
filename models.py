import datetime
import decimal
import enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from database import Base

ZERO = decimal.Decimal("0.00")


class UserRole(str, enum.Enum):
    admin = "admin"
    customer = "customer"


class TransactionStatus(str, enum.Enum):
    pending = "pending"
    claimed = "claimed"
    voided = "voided"


class TransactionKind(str, enum.Enum):
    """earn: shop credits cashback to a customer's wallet (the original flow).
    redeem: shop deducts from a customer's wallet balance (spending it back).
    Both reuse the same QR/claim plumbing — this field is what claim_transaction
    dispatches on to decide whether the wallet goes up or down."""

    earn = "earn"
    redeem = "redeem"


class WalletEntryKind(str, enum.Enum):
    earn = "earn"
    redeem = "redeem"
    adjustment = "adjustment"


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
    is_active = Column(Boolean, default=True, nullable=False)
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
    balance = Column(Numeric(10, 2), default=ZERO, nullable=False)

    customer = relationship("User", back_populates="wallets")
    shop = relationship("Shop", back_populates="wallets")
    entries = relationship("WalletEntry", back_populates="wallet", order_by="WalletEntry.created_at.desc()")


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(Integer, ForeignKey("shops.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    kind = Column(Enum(TransactionKind), default=TransactionKind.earn, nullable=False)
    # earn: amount = purchase amount, cashback_amount = credit issued.
    # redeem: amount = amount being deducted from the wallet, cashback_amount unused (0).
    amount = Column(Numeric(10, 2), nullable=False)
    cashback_amount = Column(Numeric(10, 2), default=ZERO, nullable=False)
    qr_token = Column(String, unique=True, index=True, nullable=False)
    status = Column(Enum(TransactionStatus), default=TransactionStatus.pending, nullable=False)
    # A QR left unclaimed forever would be claimable indefinitely by anyone who
    # ever saw it (e.g. a photo of a cashier's screen) — pending transactions
    # expire and can no longer be claimed after this.
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    claimed_at = Column(DateTime, nullable=True)

    shop = relationship("Shop", back_populates="transactions")
    customer = relationship("User", back_populates="transactions")
    review = relationship("Review", back_populates="transaction", uselist=False)
    wallet_entry = relationship("WalletEntry", back_populates="transaction", uselist=False)


class WalletEntry(Base):
    """Append-only ledger behind Wallet.balance — every balance change (earn,
    redeem, or an admin adjustment) writes one row here, so a balance can
    always be reconstructed/audited instead of trusting a bare mutable float."""

    __tablename__ = "wallet_entries"

    id = Column(Integer, primary_key=True, index=True)
    wallet_id = Column(Integer, ForeignKey("wallets.id"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True, index=True)
    kind = Column(Enum(WalletEntryKind), nullable=False)
    delta = Column(Numeric(10, 2), nullable=False)
    balance_after = Column(Numeric(10, 2), nullable=False)
    note = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False, index=True)

    wallet = relationship("Wallet", back_populates="entries")
    transaction = relationship("Transaction", back_populates="wallet_entry")


class Review(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, index=True)
    shop_id = Column(Integer, ForeignKey("shops.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), unique=True, nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(Text, nullable=True)
    shop_reply = Column(Text, nullable=True)
    shop_reply_at = Column(DateTime, nullable=True)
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
