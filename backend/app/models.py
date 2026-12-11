"""Database models. Every business table carries tenant_id; stock is never stored as a number,
it is the sum of StockMovement rows (the inventory ledger)."""
from __future__ import annotations
import datetime as dt
from decimal import Decimal
from sqlalchemy import (String, Integer, Numeric, Boolean, Date, DateTime, ForeignKey, Text, JSON,
                        UniqueConstraint, Index)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


Money = Numeric(12, 2)


class TenantOwned:
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)


# ---------- SaaS ----------
class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    price_inr_month: Mapped[Decimal] = mapped_column(Money, default=0)
    max_branches: Mapped[int] = mapped_column(Integer, default=1)
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    gstin: Mapped[str] = mapped_column(String(20), default="")
    drug_licence: Mapped[str] = mapped_column(String(60), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    status: Mapped[str] = mapped_column(String(20), default="trial")  # trial|active|suspended
    trial_ends: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    tax_mode: Mapped[str] = mapped_column(String(12), default="inclusive")  # MRP incl. GST (needs professional validation)
    max_discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=20)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    plan: Mapped[Plan] = relationship()


class Branch(Base, TenantOwned):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), nullable=True)
    email: Mapped[str] = mapped_column(String(160), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(30))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)  # null = platform-level
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(40), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NumberSeries(Base, TenantOwned):
    __tablename__ = "number_series"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20))
    next_no: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "kind"),)


# ---------- catalogue ----------
class Medicine(Base, TenantOwned):
    __tablename__ = "medicines"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    brand: Mapped[str] = mapped_column(String(120), default="")
    generic_name: Mapped[str] = mapped_column(String(160), default="")
    composition_text: Mapped[str] = mapped_column(String(300), default="")
    composition_key: Mapped[str] = mapped_column(String(300), index=True)  # deterministic exact-match key
    therapeutic_class: Mapped[str] = mapped_column(String(80), default="")
    strength: Mapped[str] = mapped_column(String(60), default="")
    dosage_form: Mapped[str] = mapped_column(String(30), default="tablet")
    route: Mapped[str] = mapped_column(String(20), default="oral")
    release: Mapped[str] = mapped_column(String(20), default="immediate")
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(30), default="tablets")
    hsn: Mapped[str] = mapped_column(String(12), default="3004")
    gst_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=12)
    barcode: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pack_size: Mapped[str] = mapped_column(String(40), default="")
    uom: Mapped[str] = mapped_column(String(20), default="unit")
    mrp: Mapped[Decimal] = mapped_column(Money)
    purchase_price: Mapped[Decimal] = mapped_column(Money, default=0)
    selling_price: Mapped[Decimal] = mapped_column(Money, default=0)
    rx_class: Mapped[str] = mapped_column(String(20), default="OTC")  # OTC|H|H1|X
    storage: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    image_url: Mapped[str] = mapped_column(String(300), default="")
    reorder_level: Mapped[int] = mapped_column(Integer, default=20)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|import|demo|external
    source_provider: Mapped[str] = mapped_column(String(60), default="")
    external_id: Mapped[str] = mapped_column(String(80), default="")
    image_license_ok: Mapped[bool] = mapped_column(Boolean, default=False)  # image_url is only shown when a reviewer confirms rights
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    ingredients: Mapped[list["MedicineIngredient"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    __table_args__ = (UniqueConstraint("tenant_id", "barcode"), Index("ix_med_tenant_key", "tenant_id", "composition_key"))


class MedicineIngredient(Base):
    __tablename__ = "medicine_ingredients"
    id: Mapped[int] = mapped_column(primary_key=True)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id"), index=True)
    ingredient: Mapped[str] = mapped_column(String(100))
    amount_mg: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    unit: Mapped[str] = mapped_column(String(10), default="mg")


class Supplier(Base, TenantOwned):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    gstin: Mapped[str] = mapped_column(String(20), default="")
    phone: Mapped[str] = mapped_column(String(30), default="")


class Batch(Base, TenantOwned):
    __tablename__ = "batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id"), index=True)
    batch_no: Mapped[str] = mapped_column(String(40))
    mfg_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[dt.date] = mapped_column(Date)
    purchase_rate: Mapped[Decimal] = mapped_column(Money, default=0)
    mrp: Mapped[Decimal] = mapped_column(Money)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    purchase_ref: Mapped[str] = mapped_column(String(60), default="")
    medicine: Mapped[Medicine] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("tenant_id", "branch_id", "medicine_id", "batch_no"),)


class StockMovement(Base, TenantOwned):
    """Append-only inventory ledger. qty_delta > 0 adds stock, < 0 removes it."""
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer, index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    medicine_id: Mapped[int] = mapped_column(Integer, index=True)
    qty_delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))  # opening|purchase|sale|sale_return|purchase_return|adjustment|count|transfer_out|transfer_in
    ref_type: Mapped[str] = mapped_column(String(20), default="")
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------- purchase ----------
class PurchaseInvoice(Base, TenantOwned):
    __tablename__ = "purchase_invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    invoice_no: Mapped[str] = mapped_column(String(60))
    invoice_date: Mapped[dt.date] = mapped_column(Date)
    total: Mapped[Decimal] = mapped_column(Money, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "supplier_id", "invoice_no"),)


class SupplierPayment(Base, TenantOwned):
    __tablename__ = "supplier_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    branch_id: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(Money)
    mode: Mapped[str] = mapped_column(String(20), default="bank")
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------- customers & sales ----------
class Customer(Base, TenantOwned):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(30), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    allergies: Mapped[list] = mapped_column(JSON, default=list)
    balance: Mapped[Decimal] = mapped_column(Money, default=0)  # receivable (+) or credit held (-)


class SalesInvoice(Base, TenantOwned):
    __tablename__ = "sales_invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer, index=True)
    number: Mapped[str] = mapped_column(String(30))
    client_ref: Mapped[str | None] = mapped_column(String(60), nullable=True)  # idempotency key (offline sync hook)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    user_id: Mapped[int] = mapped_column(Integer)
    gross: Mapped[Decimal] = mapped_column(Money)
    discount: Mapped[Decimal] = mapped_column(Money)
    taxable: Mapped[Decimal] = mapped_column(Money)
    gst: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    payment_mode: Mapped[str] = mapped_column(String(20))
    paid: Mapped[Decimal] = mapped_column(Money)
    rx_ref: Mapped[str] = mapped_column(String(80), default="")
    safety: Mapped[list] = mapped_column(JSON, default=list)  # alerts + reviews recorded at sale time
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lines: Mapped[list["SalesLine"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    __table_args__ = (UniqueConstraint("tenant_id", "number"), UniqueConstraint("tenant_id", "client_ref"))


class SalesLine(Base):
    __tablename__ = "sales_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("sales_invoices.id"), index=True)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    qty: Mapped[int] = mapped_column(Integer)
    mrp: Mapped[Decimal] = mapped_column(Money)
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    gst_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    amount: Mapped[Decimal] = mapped_column(Money)  # after discount, before/incl. tax per tenant tax_mode
    cost: Mapped[Decimal] = mapped_column(Money, default=0)  # batch purchase rate at sale time (profit)
    returned_qty: Mapped[int] = mapped_column(Integer, default=0)


class SalesReturn(Base, TenantOwned):
    __tablename__ = "sales_returns"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("sales_invoices.id"))
    credit_note_no: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Decimal] = mapped_column(Money)
    refund_mode: Mapped[str] = mapped_column(String(20))  # cash|upi|card|credit
    reason: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FinanceEntry(Base, TenantOwned):
    """Cashbook / accounting journal. Written by the same transaction as the business event."""
    __tablename__ = "finance_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # sale|sale_refund|supplier_payment|expense|purchase
    mode: Mapped[str] = mapped_column(String(20), default="")
    amount: Mapped[Decimal] = mapped_column(Money)  # signed: + money in / revenue, - money out
    ref_type: Mapped[str] = mapped_column(String(20), default="")
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------- safety & integrations ----------
class InteractionRule(Base):
    __tablename__ = "interaction_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    a: Mapped[str] = mapped_column(String(100))
    b: Mapped[str] = mapped_column(String(100))
    severity: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(30))


class ProviderConfig(Base, TenantOwned):
    __tablename__ = "provider_configs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(20), default="generic_rest")  # generic_rest | rxnorm | file
    base_url: Mapped[str] = mapped_column(String(200), default="")
    api_key_enc: Mapped[str] = mapped_column(Text, default="")
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # endpoint/field mapping; never contains secrets
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="unconfigured")  # unconfigured|configured|healthy|degraded|circuit_open
    timeout_s: Mapped[int] = mapped_column(Integer, default=10)
    cache_ttl_h: Mapped[int] = mapped_column(Integer, default=24)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    circuit_open_until: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ok_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    sync_terms: Mapped[list] = mapped_column(JSON, default=list)  # search terms the scheduled sync stages
    last_sync_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProviderCache(Base, TenantOwned):
    __tablename__ = "provider_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("provider_configs.id"), index=True)
    cache_key: Mapped[str] = mapped_column(String(64))
    payload: Mapped[list] = mapped_column(JSON)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("provider_id", "cache_key"),)


class ProviderLog(Base):
    """Request log. Stores operation, outcome and timing only: never keys, headers or response bodies."""
    __tablename__ = "provider_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, index=True)
    provider_id: Mapped[int] = mapped_column(Integer, index=True)
    op: Mapped[str] = mapped_column(String(20))
    query: Mapped[str] = mapped_column(String(80), default="")
    outcome: Mapped[str] = mapped_column(String(20))  # ok|cache_hit|error|rate_limited|circuit_open
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(String(200), default="")
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExternalCandidate(Base, TenantOwned):
    """Staging area: external data is never written to the master catalogue without manual verification."""
    __tablename__ = "external_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(60))
    provider_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    external_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(14), default="pending")  # pending|verified|rejected|linked
    match_status: Mapped[str] = mapped_column(String(16), default="")  # new|duplicate|possible_match
    match_medicine_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    medicine_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "provider", "external_id", name="uq_extcand_tenant_provider_extid"),)


# ---------- purchase orders, accounting, subscriptions, support ----------
class PurchaseLine(Base):
    __tablename__ = "purchase_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("purchase_invoices.id"), index=True)
    medicine_id: Mapped[int] = mapped_column(Integer)
    batch_id: Mapped[int] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)
    rate: Mapped[Decimal] = mapped_column(Money)
    gst_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)  # input GST; rate is treated as GST-exclusive


class PurchaseOrder(Base, TenantOwned):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    number: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|sent|partial|received|cancelled
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lines: Mapped[list["PurchaseOrderLine"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    __table_args__ = (UniqueConstraint("tenant_id", "number"),)


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    medicine_id: Mapped[int] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)
    rate: Mapped[Decimal] = mapped_column(Money, default=0)
    received_qty: Mapped[int] = mapped_column(Integer, default=0)


class Expense(Base, TenantOwned):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Money)
    mode: Mapped[str] = mapped_column(String(20), default="cash")
    on_date: Mapped[dt.date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(160), default="")


class SubscriptionInvoice(Base):
    """Platform billing of a pharmacy tenant. Payment is recorded manually: no payment gateway is connected."""
    __tablename__ = "subscription_invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    plan_code: Mapped[str] = mapped_column(String(30))
    period_start: Mapped[dt.date] = mapped_column(Date)
    period_end: Mapped[dt.date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    gst: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open|paid|void
    paid_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_ref: Mapped[str] = mapped_column(String(80), default="")


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    user_id: Mapped[int] = mapped_column(Integer)
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open|answered|closed
    reply: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
