"""Canonical registry of 80 interconnected enterprise tables across 8 business domains."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PiiType = Literal["email", "phone", "ssn", "salary", "address", "ip", "secret", "name"]


@dataclass(frozen=True)
class ColumnDef:
    """Column metadata including DuckDB SQL type, keys, description, and PII classification."""

    name: str
    data_type: str
    description: str
    primary_key: bool = False
    nullable: bool = False
    foreign_key: tuple[str, str] | None = None
    pii_type: PiiType | None = None


@dataclass(frozen=True)
class TableDef:
    """Table metadata across one of the 8 enterprise domains."""

    name: str
    domain: str
    description: str
    columns: tuple[ColumnDef, ...]
    tags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def has_pii(self) -> bool:
        return any(c.pii_type is not None for c in self.columns)

    @property
    def pii_columns(self) -> dict[str, PiiType]:
        return {c.name: c.pii_type for c in self.columns if c.pii_type is not None}

    @property
    def foreign_keys(self) -> list[tuple[str, str, str]]:
        return [
            (c.name, c.foreign_key[0], c.foreign_key[1])
            for c in self.columns
            if c.foreign_key is not None
        ]

    def to_ddl(self) -> str:
        col_lines = []
        for col in self.columns:
            pk = " PRIMARY KEY" if col.primary_key else ""
            pii = f" [PII:{col.pii_type}]" if col.pii_type else ""
            fk = f" -> {col.foreign_key[0]}.{col.foreign_key[1]}" if col.foreign_key else ""
            col_lines.append(f"  {col.name} {col.data_type}{pk} -- {col.description}{fk}{pii}")
        return f"TABLE {self.name} ({self.domain}): {self.description}\n" + "\n".join(col_lines)


def _c(
    name: str,
    data_type: str,
    description: str,
    *,
    pk: bool = False,
    nullable: bool = False,
    fk: tuple[str, str] | None = None,
    pii: PiiType | None = None,
) -> ColumnDef:
    return ColumnDef(
        name=name,
        data_type=data_type,
        description=description,
        primary_key=pk,
        nullable=nullable,
        foreign_key=fk,
        pii_type=pii,
    )


DOMAINS: tuple[str, ...] = (
    "Core & Identity",
    "E-Commerce & Catalog",
    "Orders & Fulfillment",
    "Subscriptions & Billing",
    "Marketing & Attribution",
    "Support & CRM",
    "Finance & Accounting",
    "HR & Operations",
)


def _build_registry() -> dict[str, TableDef]:
    tables: list[TableDef] = [
        # ==================== 1. Core & Identity (10) ====================
        TableDef(
            "organizations",
            "Core & Identity",
            "B2B customer organizations and enterprise tenants",
            (
                _c("org_id", "INTEGER", "Unique organization ID", pk=True),
                _c("org_name", "VARCHAR", "Organization legal name"),
                _c("industry", "VARCHAR", "Industry vertical e.g. SaaS, Retail, FinTech"),
                _c("tier", "VARCHAR", "Customer segment: enterprise, mid_market, smb"),
                _c("country", "VARCHAR", "Headquarters ISO country code"),
                _c("created_at", "TIMESTAMP", "Organization creation timestamp"),
            ),
            ("tenant", "customer", "company", "b2b"),
        ),
        TableDef(
            "accounts",
            "Core & Identity",
            "Billing and workspace accounts owned by organizations",
            (
                _c("account_id", "INTEGER", "Unique account ID", pk=True),
                _c("org_id", "INTEGER", "Parent organization", fk=("organizations", "org_id")),
                _c("account_name", "VARCHAR", "Account display name"),
                _c("status", "VARCHAR", "Account status: active, suspended, churned"),
                _c("region", "VARCHAR", "Geographic sales region: NA, EMEA, APAC, LATAM"),
                _c("created_at", "TIMESTAMP", "Account creation timestamp"),
            ),
            ("account", "region", "status"),
        ),
        TableDef(
            "users",
            "Core & Identity",
            "Registered end users and customer contacts",
            (
                _c("user_id", "INTEGER", "Unique user ID", pk=True),
                _c("account_id", "INTEGER", "Associated account", fk=("accounts", "account_id")),
                _c("full_name", "VARCHAR", "User full name", pii="name"),
                _c("email", "VARCHAR", "User primary email address", pii="email"),
                _c("phone", "VARCHAR", "User phone number", pii="phone"),
                _c("country", "VARCHAR", "User country code"),
                _c("signup_channel", "VARCHAR", "Acquisition source: organic, paid, referral"),
                _c("is_active", "BOOLEAN", "Whether user account is active"),
                _c("created_at", "TIMESTAMP", "Signup timestamp"),
            ),
            ("customer", "user", "pii", "signup"),
        ),
        TableDef(
            "teams",
            "Core & Identity",
            "Functional teams inside customer organizations",
            (
                _c("team_id", "INTEGER", "Unique team ID", pk=True),
                _c("org_id", "INTEGER", "Parent organization", fk=("organizations", "org_id")),
                _c("team_name", "VARCHAR", "Team name"),
                _c("created_at", "TIMESTAMP", "Team creation timestamp"),
            ),
            ("team", "workspace"),
        ),
        TableDef(
            "roles",
            "Core & Identity",
            "RBAC role definitions",
            (
                _c("role_id", "INTEGER", "Unique role ID", pk=True),
                _c("role_name", "VARCHAR", "Role identifier e.g. admin, analyst, viewer"),
                _c("description", "VARCHAR", "Role summary"),
            ),
            ("rbac", "security"),
        ),
        TableDef(
            "permissions",
            "Core & Identity",
            "Granular capability permissions",
            (
                _c("permission_id", "INTEGER", "Unique permission ID", pk=True),
                _c("permission_key", "VARCHAR", "Permission key e.g. billing.read"),
                _c("resource", "VARCHAR", "Target resource domain"),
            ),
            ("rbac", "security"),
        ),
        TableDef(
            "user_roles",
            "Core & Identity",
            "Mapping of users to assigned RBAC roles and teams",
            (
                _c("user_role_id", "INTEGER", "Mapping ID", pk=True),
                _c("user_id", "INTEGER", "Assigned user", fk=("users", "user_id")),
                _c("role_id", "INTEGER", "Assigned role", fk=("roles", "role_id")),
                _c("team_id", "INTEGER", "Scoped team", fk=("teams", "team_id")),
                _c("granted_at", "TIMESTAMP", "Grant timestamp"),
            ),
            ("rbac", "membership"),
        ),
        TableDef(
            "sessions",
            "Core & Identity",
            "User authentication sessions",
            (
                _c("session_id", "INTEGER", "Unique session ID", pk=True),
                _c("user_id", "INTEGER", "Authenticated user", fk=("users", "user_id")),
                _c("ip_address", "VARCHAR", "Client IP address", pii="ip"),
                _c("device_type", "VARCHAR", "web, ios, android, api"),
                _c("started_at", "TIMESTAMP", "Session start time"),
                _c("expires_at", "TIMESTAMP", "Session expiration time"),
            ),
            ("auth", "login", "pii"),
        ),
        TableDef(
            "audit_logs",
            "Core & Identity",
            "Security and compliance audit event trail",
            (
                _c("audit_id", "INTEGER", "Audit log ID", pk=True),
                _c("user_id", "INTEGER", "Acting user", fk=("users", "user_id")),
                _c("org_id", "INTEGER", "Organization context", fk=("organizations", "org_id")),
                _c("action", "VARCHAR", "Action executed e.g. export, login, role_change"),
                _c("resource_type", "VARCHAR", "Affected entity type"),
                _c("status", "VARCHAR", "success or denied"),
                _c("created_at", "TIMESTAMP", "Event timestamp"),
            ),
            ("security", "compliance", "audit"),
        ),
        TableDef(
            "api_keys",
            "Core & Identity",
            "Programmatic API credentials per account",
            (
                _c("api_key_id", "INTEGER", "API key ID", pk=True),
                _c("account_id", "INTEGER", "Owning account", fk=("accounts", "account_id")),
                _c("key_prefix", "VARCHAR", "Public key prefix"),
                _c("key_hash", "VARCHAR", "Hashed API secret", pii="secret"),
                _c("is_revoked", "BOOLEAN", "Revocation flag"),
                _c("created_at", "TIMESTAMP", "Creation timestamp"),
            ),
            ("api", "credentials", "pii"),
        ),
        # ==================== 2. E-Commerce & Catalog (10) ====================
        TableDef(
            "categories",
            "E-Commerce & Catalog",
            "Hierarchical product categories",
            (
                _c("category_id", "INTEGER", "Unique category ID", pk=True),
                _c("category_name", "VARCHAR", "Category name"),
                _c("department_group", "VARCHAR", "Top-level merchandise group"),
            ),
            ("catalog", "taxonomy"),
        ),
        TableDef(
            "brands",
            "E-Commerce & Catalog",
            "Product manufacturers and brand labels",
            (
                _c("brand_id", "INTEGER", "Unique brand ID", pk=True),
                _c("brand_name", "VARCHAR", "Brand name"),
                _c("country", "VARCHAR", "Brand origin country"),
            ),
            ("catalog", "brand"),
        ),
        TableDef(
            "suppliers",
            "E-Commerce & Catalog",
            "Wholesale inventory suppliers and vendors",
            (
                _c("supplier_id", "INTEGER", "Unique supplier ID", pk=True),
                _c("supplier_name", "VARCHAR", "Supplier company name"),
                _c("contact_email", "VARCHAR", "Supplier contact email", pii="email"),
                _c("lead_time_days", "INTEGER", "Average replenishment lead time in days"),
                _c("reliability_score", "DOUBLE", "On-time delivery score 0..1"),
            ),
            ("supply_chain", "vendor"),
        ),
        TableDef(
            "products",
            "E-Commerce & Catalog",
            "SKU catalog with unit cost and list price",
            (
                _c("product_id", "INTEGER", "Unique product ID", pk=True),
                _c("sku", "VARCHAR", "Stock keeping unit code"),
                _c("product_name", "VARCHAR", "Product title"),
                _c("category_id", "INTEGER", "Product category", fk=("categories", "category_id")),
                _c("brand_id", "INTEGER", "Product brand", fk=("brands", "brand_id")),
                _c("supplier_id", "INTEGER", "Primary supplier", fk=("suppliers", "supplier_id")),
                _c("unit_cost", "DOUBLE", "Wholesale unit cost USD"),
                _c("list_price", "DOUBLE", "Retail list price USD"),
                _c("is_active", "BOOLEAN", "Active catalog flag"),
            ),
            ("catalog", "sku", "margin", "price"),
        ),
        TableDef(
            "warehouses",
            "E-Commerce & Catalog",
            "Physical fulfillment centers and storage warehouses",
            (
                _c("warehouse_id", "INTEGER", "Unique warehouse ID", pk=True),
                _c("warehouse_code", "VARCHAR", "Short warehouse code"),
                _c("region", "VARCHAR", "Geographic region"),
                _c("city", "VARCHAR", "City location"),
                _c("capacity_units", "INTEGER", "Max unit storage capacity"),
            ),
            ("fulfillment", "logistics"),
        ),
        TableDef(
            "inventory_levels",
            "E-Commerce & Catalog",
            "Current on-hand and reserved stock per warehouse and product",
            (
                _c("inventory_id", "INTEGER", "Inventory record ID", pk=True),
                _c("product_id", "INTEGER", "Product SKU", fk=("products", "product_id")),
                _c("warehouse_id", "INTEGER", "Fulfillment warehouse", fk=("warehouses", "warehouse_id")),
                _c("on_hand_qty", "INTEGER", "Units physically in stock"),
                _c("reserved_qty", "INTEGER", "Units reserved for open orders"),
                _c("reorder_point", "INTEGER", "Minimum threshold triggering reorder"),
                _c("updated_at", "TIMESTAMP", "Last stock count update"),
            ),
            ("stock", "inventory"),
        ),
        TableDef(
            "inventory_movements",
            "E-Commerce & Catalog",
            "Stock ledger receipts, picks, and adjustments",
            (
                _c("movement_id", "INTEGER", "Movement ID", pk=True),
                _c("product_id", "INTEGER", "Product SKU", fk=("products", "product_id")),
                _c("warehouse_id", "INTEGER", "Warehouse", fk=("warehouses", "warehouse_id")),
                _c("movement_type", "VARCHAR", "inbound, outbound, adjustment, return"),
                _c("quantity_delta", "INTEGER", "Signed quantity change"),
                _c("occurred_at", "TIMESTAMP", "Movement timestamp"),
            ),
            ("stock", "ledger"),
        ),
        TableDef(
            "price_books",
            "E-Commerce & Catalog",
            "Regional and customer-tier pricing overrides",
            (
                _c("price_book_id", "INTEGER", "Price book ID", pk=True),
                _c("product_id", "INTEGER", "Product SKU", fk=("products", "product_id")),
                _c("region", "VARCHAR", "Target region"),
                _c("currency", "VARCHAR", "ISO currency code"),
                _c("effective_price", "DOUBLE", "Override price in target currency"),
                _c("valid_from", "DATE", "Start date"),
            ),
            ("pricing", "regional"),
        ),
        TableDef(
            "discounts",
            "E-Commerce & Catalog",
            "Catalog promotional discounts and markdown rules",
            (
                _c("discount_id", "INTEGER", "Discount ID", pk=True),
                _c("discount_name", "VARCHAR", "Promotion title"),
                _c("category_id", "INTEGER", "Target category", fk=("categories", "category_id")),
                _c("discount_pct", "DOUBLE", "Percentage off 0..100"),
                _c("starts_at", "DATE", "Start date"),
                _c("ends_at", "DATE", "End date"),
            ),
            ("promotion", "markdown"),
        ),
        TableDef(
            "bundles",
            "E-Commerce & Catalog",
            "Product bundle packages and component SKUs",
            (
                _c("bundle_id", "INTEGER", "Bundle ID", pk=True),
                _c("bundle_name", "VARCHAR", "Bundle display name"),
                _c("primary_product_id", "INTEGER", "Lead product", fk=("products", "product_id")),
                _c("component_product_id", "INTEGER", "Included product", fk=("products", "product_id")),
                _c("bundle_price", "DOUBLE", "Combined bundle price USD"),
            ),
            ("catalog", "bundle"),
        ),
        # ==================== 3. Orders & Fulfillment (10) ====================
        TableDef(
            "orders",
            "Orders & Fulfillment",
            "Customer purchase orders with gross, discount, tax, and net totals",
            (
                _c("order_id", "INTEGER", "Unique order ID", pk=True),
                _c("user_id", "INTEGER", "Ordering customer", fk=("users", "user_id")),
                _c("account_id", "INTEGER", "Customer account", fk=("accounts", "account_id")),
                _c("status", "VARCHAR", "completed, shipped, processing, cancelled, refunded"),
                _c("currency", "VARCHAR", "Order currency"),
                _c("gross_amount", "DOUBLE", "Subtotal before discounts USD"),
                _c("discount_amount", "DOUBLE", "Applied discount USD"),
                _c("tax_amount", "DOUBLE", "Sales tax USD"),
                _c("net_amount", "DOUBLE", "Net order revenue USD"),
                _c("shipping_address", "VARCHAR", "Customer delivery address", pii="address"),
                _c("ordered_at", "TIMESTAMP", "Order placement timestamp"),
            ),
            ("sales", "revenue", "gmv", "aov", "orders"),
        ),
        TableDef(
            "order_items",
            "Orders & Fulfillment",
            "Line items within each customer order",
            (
                _c("order_item_id", "INTEGER", "Order line item ID", pk=True),
                _c("order_id", "INTEGER", "Parent order", fk=("orders", "order_id")),
                _c("product_id", "INTEGER", "Purchased product", fk=("products", "product_id")),
                _c("warehouse_id", "INTEGER", "Fulfilling warehouse", fk=("warehouses", "warehouse_id")),
                _c("quantity", "INTEGER", "Units ordered"),
                _c("unit_price", "DOUBLE", "Selling price per unit USD"),
                _c("line_total", "DOUBLE", "Extended line revenue USD"),
            ),
            ("sales", "line_items", "product_revenue"),
        ),
        TableDef(
            "carts",
            "Orders & Fulfillment",
            "Active and abandoned shopping carts",
            (
                _c("cart_id", "INTEGER", "Unique cart ID", pk=True),
                _c("user_id", "INTEGER", "Shopper user", fk=("users", "user_id")),
                _c("status", "VARCHAR", "active, converted, abandoned"),
                _c("created_at", "TIMESTAMP", "Cart creation timestamp"),
                _c("updated_at", "TIMESTAMP", "Last cart activity"),
            ),
            ("funnel", "checkout"),
        ),
        TableDef(
            "cart_items",
            "Orders & Fulfillment",
            "Products added to shopping carts",
            (
                _c("cart_item_id", "INTEGER", "Cart item ID", pk=True),
                _c("cart_id", "INTEGER", "Parent cart", fk=("carts", "cart_id")),
                _c("product_id", "INTEGER", "Product SKU", fk=("products", "product_id")),
                _c("quantity", "INTEGER", "Units in cart"),
                _c("added_at", "TIMESTAMP", "Timestamp added"),
            ),
            ("funnel", "cart"),
        ),
        TableDef(
            "payments",
            "Orders & Fulfillment",
            "Order payment transactions and processor statuses",
            (
                _c("payment_id", "INTEGER", "Payment ID", pk=True),
                _c("order_id", "INTEGER", "Paid order", fk=("orders", "order_id")),
                _c("provider", "VARCHAR", "stripe, adyen, paypal, ach"),
                _c("payment_status", "VARCHAR", "captured, pending, failed"),
                _c("amount", "DOUBLE", "Payment amount USD"),
                _c("paid_at", "TIMESTAMP", "Settlement timestamp"),
            ),
            ("payments", "cashflow"),
        ),
        TableDef(
            "refunds",
            "Orders & Fulfillment",
            "Customer order refunds and reasons",
            (
                _c("refund_id", "INTEGER", "Refund ID", pk=True),
                _c("order_id", "INTEGER", "Refunded order", fk=("orders", "order_id")),
                _c("payment_id", "INTEGER", "Original payment", fk=("payments", "payment_id")),
                _c("reason", "VARCHAR", "damaged, late_delivery, customer_remorse, billing_error"),
                _c("refund_amount", "DOUBLE", "Refunded amount USD"),
                _c("refunded_at", "TIMESTAMP", "Refund timestamp"),
            ),
            ("refunds", "net_revenue"),
        ),
        TableDef(
            "carriers",
            "Orders & Fulfillment",
            "Shipping carriers and service tiers",
            (
                _c("carrier_id", "INTEGER", "Carrier ID", pk=True),
                _c("carrier_name", "VARCHAR", "UPS, FedEx, DHL, USPS"),
                _c("service_level", "VARCHAR", "ground, two_day, overnight"),
                _c("avg_cost_per_pkg", "DOUBLE", "Average shipping cost USD"),
            ),
            ("shipping", "logistics"),
        ),
        TableDef(
            "shipments",
            "Orders & Fulfillment",
            "Outbound shipments fulfilling orders",
            (
                _c("shipment_id", "INTEGER", "Shipment ID", pk=True),
                _c("order_id", "INTEGER", "Order", fk=("orders", "order_id")),
                _c("warehouse_id", "INTEGER", "Origin warehouse", fk=("warehouses", "warehouse_id")),
                _c("carrier_id", "INTEGER", "Shipping carrier", fk=("carriers", "carrier_id")),
                _c("tracking_number", "VARCHAR", "Carrier tracking code"),
                _c("shipping_cost", "DOUBLE", "Actual shipping fee USD"),
                _c("shipped_at", "TIMESTAMP", "Dispatch timestamp"),
                _c("delivered_at", "TIMESTAMP", "Delivery timestamp", nullable=True),
            ),
            ("delivery", "logistics"),
        ),
        TableDef(
            "delivery_events",
            "Orders & Fulfillment",
            "Carrier milestone tracking events",
            (
                _c("event_id", "INTEGER", "Tracking event ID", pk=True),
                _c("shipment_id", "INTEGER", "Shipment", fk=("shipments", "shipment_id")),
                _c("event_type", "VARCHAR", "label_created, in_transit, out_for_delivery, delivered, exception"),
                _c("location", "VARCHAR", "Scan hub city"),
                _c("event_at", "TIMESTAMP", "Scan timestamp"),
            ),
            ("tracking", "delivery"),
        ),
        TableDef(
            "returns",
            "Orders & Fulfillment",
            "Product return merchandise authorizations (RMA)",
            (
                _c("return_id", "INTEGER", "Return ID", pk=True),
                _c("order_item_id", "INTEGER", "Returned item", fk=("order_items", "order_item_id")),
                _c("reason_code", "VARCHAR", "defective, wrong_size, not_as_described"),
                _c("condition", "VARCHAR", "unopened, used, damaged"),
                _c("returned_at", "TIMESTAMP", "Return receipt timestamp"),
            ),
            ("returns", "quality"),
        ),
        # ==================== 4. Subscriptions & Billing (10) ====================
        TableDef(
            "plans",
            "Subscriptions & Billing",
            "SaaS subscription plans and recurring pricing",
            (
                _c("plan_id", "INTEGER", "Plan ID", pk=True),
                _c("plan_name", "VARCHAR", "Starter, Growth, Enterprise"),
                _c("billing_interval", "VARCHAR", "monthly or annual"),
                _c("monthly_price", "DOUBLE", "Normalized monthly recurring price USD"),
                _c("included_seats", "INTEGER", "Base seat allowance"),
            ),
            ("saas", "pricing", "mrr", "arr"),
        ),
        TableDef(
            "subscriptions",
            "Subscriptions & Billing",
            "Customer SaaS subscriptions and MRR commitments",
            (
                _c("subscription_id", "INTEGER", "Subscription ID", pk=True),
                _c("account_id", "INTEGER", "Subscribing account", fk=("accounts", "account_id")),
                _c("plan_id", "INTEGER", "Subscribed plan", fk=("plans", "plan_id")),
                _c("status", "VARCHAR", "active, trialing, past_due, cancelled"),
                _c("seats", "INTEGER", "Purchased seat count"),
                _c("mrr_amount", "DOUBLE", "Monthly recurring revenue USD"),
                _c("started_at", "DATE", "Subscription start date"),
                _c("cancelled_at", "DATE", "Cancellation date if churned", nullable=True),
            ),
            ("mrr", "arr", "churn", "saas"),
        ),
        TableDef(
            "billing_cycles",
            "Subscriptions & Billing",
            "Monthly billing periods per subscription",
            (
                _c("cycle_id", "INTEGER", "Billing cycle ID", pk=True),
                _c("subscription_id", "INTEGER", "Subscription", fk=("subscriptions", "subscription_id")),
                _c("cycle_start", "DATE", "Period start"),
                _c("cycle_end", "DATE", "Period end"),
                _c("status", "VARCHAR", "closed, open, invoiced"),
            ),
            ("billing", "period"),
        ),
        TableDef(
            "invoices",
            "Subscriptions & Billing",
            "Customer billing invoices",
            (
                _c("invoice_id", "INTEGER", "Invoice ID", pk=True),
                _c("account_id", "INTEGER", "Billed account", fk=("accounts", "account_id")),
                _c("subscription_id", "INTEGER", "Subscription", fk=("subscriptions", "subscription_id")),
                _c("status", "VARCHAR", "paid, open, overdue, void"),
                _c("subtotal_amount", "DOUBLE", "Pre-tax invoice subtotal USD"),
                _c("tax_amount", "DOUBLE", "Invoice tax USD"),
                _c("total_amount", "DOUBLE", "Total billed amount USD"),
                _c("issued_at", "DATE", "Invoice issue date"),
                _c("paid_at", "DATE", "Invoice settlement date", nullable=True),
            ),
            ("billing", "collections", "ar"),
        ),
        TableDef(
            "invoice_lines",
            "Subscriptions & Billing",
            "Line items on subscription invoices",
            (
                _c("invoice_line_id", "INTEGER", "Invoice line ID", pk=True),
                _c("invoice_id", "INTEGER", "Parent invoice", fk=("invoices", "invoice_id")),
                _c("description", "VARCHAR", "Charge description"),
                _c("charge_type", "VARCHAR", "base_plan, overage, addon, discount"),
                _c("amount", "DOUBLE", "Line amount USD"),
            ),
            ("billing", "line_items"),
        ),
        TableDef(
            "usage_events",
            "Subscriptions & Billing",
            "Metered API/query usage events for billing",
            (
                _c("usage_id", "INTEGER", "Usage event ID", pk=True),
                _c("account_id", "INTEGER", "Consuming account", fk=("accounts", "account_id")),
                _c("subscription_id", "INTEGER", "Subscription", fk=("subscriptions", "subscription_id")),
                _c("metric_name", "VARCHAR", "api_calls, storage_gb, compute_hours"),
                _c("quantity", "DOUBLE", "Consumed units"),
                _c("recorded_at", "TIMESTAMP", "Meter timestamp"),
            ),
            ("metered", "telemetry"),
        ),
        TableDef(
            "credit_notes",
            "Subscriptions & Billing",
            "Billing credit memos issued to accounts",
            (
                _c("credit_note_id", "INTEGER", "Credit note ID", pk=True),
                _c("invoice_id", "INTEGER", "Credited invoice", fk=("invoices", "invoice_id")),
                _c("amount", "DOUBLE", "Credit amount USD"),
                _c("reason", "VARCHAR", "sla_credit, overcharge, goodwill"),
                _c("issued_at", "DATE", "Issue date"),
            ),
            ("billing", "credits"),
        ),
        TableDef(
            "tax_rates",
            "Subscriptions & Billing",
            "Regional sales and VAT tax rates",
            (
                _c("tax_rate_id", "INTEGER", "Tax rate ID", pk=True),
                _c("country", "VARCHAR", "Country code"),
                _c("region", "VARCHAR", "State/region"),
                _c("rate_pct", "DOUBLE", "Tax percentage"),
            ),
            ("tax", "compliance"),
        ),
        TableDef(
            "payment_methods",
            "Subscriptions & Billing",
            "Saved customer payment instruments",
            (
                _c("payment_method_id", "INTEGER", "Payment method ID", pk=True),
                _c("account_id", "INTEGER", "Owning account", fk=("accounts", "account_id")),
                _c("method_type", "VARCHAR", "card, ach, wire"),
                _c("last4", "VARCHAR", "Last 4 digits"),
                _c("is_default", "BOOLEAN", "Default instrument flag"),
            ),
            ("billing", "cards"),
        ),
        TableDef(
            "dunning_events",
            "Subscriptions & Billing",
            "Failed payment retry and collections events",
            (
                _c("dunning_id", "INTEGER", "Dunning event ID", pk=True),
                _c("invoice_id", "INTEGER", "Overdue invoice", fk=("invoices", "invoice_id")),
                _c("attempt_number", "INTEGER", "Retry attempt count"),
                _c("outcome", "VARCHAR", "recovered, failed, escalated"),
                _c("attempted_at", "TIMESTAMP", "Attempt timestamp"),
            ),
            ("collections", "churn"),
        ),
        # ==================== 5. Marketing & Attribution (10) ====================
        TableDef(
            "campaigns",
            "Marketing & Attribution",
            "Marketing acquisition campaigns and budgets",
            (
                _c("campaign_id", "INTEGER", "Campaign ID", pk=True),
                _c("campaign_name", "VARCHAR", "Campaign name"),
                _c("channel", "VARCHAR", "paid_search, paid_social, email, content, events"),
                _c("budget", "DOUBLE", "Allocated campaign budget USD"),
                _c("starts_at", "DATE", "Campaign start date"),
                _c("ends_at", "DATE", "Campaign end date"),
            ),
            ("marketing", "cac", "roas"),
        ),
        TableDef(
            "ad_groups",
            "Marketing & Attribution",
            "Ad sets within marketing campaigns",
            (
                _c("ad_group_id", "INTEGER", "Ad group ID", pk=True),
                _c("campaign_id", "INTEGER", "Parent campaign", fk=("campaigns", "campaign_id")),
                _c("ad_group_name", "VARCHAR", "Ad group title"),
                _c("target_audience", "VARCHAR", "Audience segment"),
            ),
            ("marketing", "ads"),
        ),
        TableDef(
            "creatives",
            "Marketing & Attribution",
            "Ad creatives and messaging variants",
            (
                _c("creative_id", "INTEGER", "Creative ID", pk=True),
                _c("ad_group_id", "INTEGER", "Parent ad group", fk=("ad_groups", "ad_group_id")),
                _c("format", "VARCHAR", "video, carousel, banner, text"),
                _c("headline", "VARCHAR", "Ad headline"),
            ),
            ("marketing", "creative"),
        ),
        TableDef(
            "ad_spend_daily",
            "Marketing & Attribution",
            "Daily marketing ad spend, impressions, and clicks",
            (
                _c("spend_id", "INTEGER", "Daily spend record ID", pk=True),
                _c("campaign_id", "INTEGER", "Campaign", fk=("campaigns", "campaign_id")),
                _c("spend_date", "DATE", "Date of spend"),
                _c("impressions", "INTEGER", "Ad impressions"),
                _c("clicks", "INTEGER", "Ad clicks"),
                _c("spend_amount", "DOUBLE", "Actual ad spend USD"),
            ),
            ("marketing", "spend", "cac", "roas"),
        ),
        TableDef(
            "web_sessions",
            "Marketing & Attribution",
            "Website visitor sessions with UTM attribution",
            (
                _c("web_session_id", "INTEGER", "Web session ID", pk=True),
                _c("user_id", "INTEGER", "Identified user if logged in", fk=("users", "user_id"), nullable=True),
                _c("campaign_id", "INTEGER", "Attributed campaign", fk=("campaigns", "campaign_id"), nullable=True),
                _c("utm_source", "VARCHAR", "Traffic source"),
                _c("device", "VARCHAR", "desktop, mobile, tablet"),
                _c("started_at", "TIMESTAMP", "Session timestamp"),
            ),
            ("analytics", "traffic"),
        ),
        TableDef(
            "page_views",
            "Marketing & Attribution",
            "Web page view events",
            (
                _c("page_view_id", "INTEGER", "Page view ID", pk=True),
                _c("web_session_id", "INTEGER", "Parent web session", fk=("web_sessions", "web_session_id")),
                _c("path", "VARCHAR", "URL path"),
                _c("duration_sec", "INTEGER", "Time on page seconds"),
                _c("viewed_at", "TIMESTAMP", "Timestamp"),
            ),
            ("analytics", "behavior"),
        ),
        TableDef(
            "attribution_touches",
            "Marketing & Attribution",
            "Multi-touch conversion attribution credits",
            (
                _c("touch_id", "INTEGER", "Touch ID", pk=True),
                _c("user_id", "INTEGER", "Converted user", fk=("users", "user_id")),
                _c("campaign_id", "INTEGER", "Touched campaign", fk=("campaigns", "campaign_id")),
                _c("order_id", "INTEGER", "Attributed order", fk=("orders", "order_id")),
                _c("touch_weight", "DOUBLE", "Attribution credit weight 0..1"),
                _c("touched_at", "TIMESTAMP", "Touch timestamp"),
            ),
            ("attribution", "roas"),
        ),
        TableDef(
            "email_sends",
            "Marketing & Attribution",
            "Lifecycle email sends and engagement flags",
            (
                _c("email_send_id", "INTEGER", "Email send ID", pk=True),
                _c("campaign_id", "INTEGER", "Campaign", fk=("campaigns", "campaign_id")),
                _c("user_id", "INTEGER", "Recipient user", fk=("users", "user_id")),
                _c("opened", "BOOLEAN", "Email opened flag"),
                _c("clicked", "BOOLEAN", "CTA clicked flag"),
                _c("sent_at", "TIMESTAMP", "Send timestamp"),
            ),
            ("email", "engagement"),
        ),
        TableDef(
            "promo_codes",
            "Marketing & Attribution",
            "Coupon and promotional code redemptions",
            (
                _c("promo_id", "INTEGER", "Promo ID", pk=True),
                _c("code", "VARCHAR", "Promo code string"),
                _c("campaign_id", "INTEGER", "Originating campaign", fk=("campaigns", "campaign_id")),
                _c("discount_amount", "DOUBLE", "Fixed discount USD"),
                _c("redemption_count", "INTEGER", "Total redemptions"),
            ),
            ("promotions", "coupons"),
        ),
        TableDef(
            "referrals",
            "Marketing & Attribution",
            "Customer referral invites and conversions",
            (
                _c("referral_id", "INTEGER", "Referral ID", pk=True),
                _c("referrer_user_id", "INTEGER", "Inviting user", fk=("users", "user_id")),
                _c("referred_user_id", "INTEGER", "Invited user", fk=("users", "user_id")),
                _c("reward_amount", "DOUBLE", "Referral credit USD"),
                _c("converted_at", "TIMESTAMP", "Conversion timestamp"),
            ),
            ("growth", "referral"),
        ),
        # ==================== 6. Support & CRM (10) ====================
        TableDef(
            "pipeline_stages",
            "Support & CRM",
            "CRM sales funnel stage definitions",
            (
                _c("stage_id", "INTEGER", "Stage ID", pk=True),
                _c("stage_name", "VARCHAR", "Discovery, Qualification, Proposal, Negotiation, Closed Won, Closed Lost"),
                _c("stage_order", "INTEGER", "Sequential funnel order"),
                _c("win_probability", "DOUBLE", "Expected close probability 0..1"),
            ),
            ("crm", "pipeline"),
        ),
        TableDef(
            "leads",
            "Support & CRM",
            "Inbound and outbound sales leads",
            (
                _c("lead_id", "INTEGER", "Lead ID", pk=True),
                _c("campaign_id", "INTEGER", "Source campaign", fk=("campaigns", "campaign_id"), nullable=True),
                _c("lead_name", "VARCHAR", "Contact full name", pii="name"),
                _c("lead_email", "VARCHAR", "Contact email", pii="email"),
                _c("company", "VARCHAR", "Prospect company"),
                _c("status", "VARCHAR", "new, qualified, converted, disqualified"),
                _c("created_at", "TIMESTAMP", "Creation timestamp"),
            ),
            ("crm", "leads", "pii"),
        ),
        TableDef(
            "opportunities",
            "Support & CRM",
            "B2B sales deals in pipeline",
            (
                _c("opportunity_id", "INTEGER", "Opportunity ID", pk=True),
                _c("account_id", "INTEGER", "Target account", fk=("accounts", "account_id")),
                _c("stage_id", "INTEGER", "Current stage", fk=("pipeline_stages", "stage_id")),
                _c("owner_name", "VARCHAR", "Sales rep name"),
                _c("amount", "DOUBLE", "Expected ACV deal value USD"),
                _c("close_date", "DATE", "Expected or actual close date"),
                _c("is_won", "BOOLEAN", "Closed-won indicator"),
            ),
            ("crm", "deals", "pipeline", "acv"),
        ),
        TableDef(
            "activities",
            "Support & CRM",
            "Sales calls, demos, and account touchpoints",
            (
                _c("activity_id", "INTEGER", "Activity ID", pk=True),
                _c("opportunity_id", "INTEGER", "Related deal", fk=("opportunities", "opportunity_id")),
                _c("activity_type", "VARCHAR", "call, demo, email, executive_review"),
                _c("outcome", "VARCHAR", "completed, no_show, rescheduled"),
                _c("occurred_at", "TIMESTAMP", "Activity timestamp"),
            ),
            ("crm", "sales_activity"),
        ),
        TableDef(
            "sla_policies",
            "Support & CRM",
            "Customer support SLA response targets",
            (
                _c("sla_id", "INTEGER", "SLA policy ID", pk=True),
                _c("policy_name", "VARCHAR", "Enterprise P1, Standard P2, etc."),
                _c("priority", "VARCHAR", "urgent, high, medium, low"),
                _c("first_response_mins", "INTEGER", "Target first response minutes"),
                _c("resolution_hours", "INTEGER", "Target resolution hours"),
            ),
            ("support", "sla"),
        ),
        TableDef(
            "tickets",
            "Support & CRM",
            "Customer support tickets and SLA compliance",
            (
                _c("ticket_id", "INTEGER", "Ticket ID", pk=True),
                _c("account_id", "INTEGER", "Reporting account", fk=("accounts", "account_id")),
                _c("user_id", "INTEGER", "Requesting user", fk=("users", "user_id")),
                _c("sla_id", "INTEGER", "Applied SLA policy", fk=("sla_policies", "sla_id")),
                _c("category", "VARCHAR", "billing, bug, access, integration, shipping"),
                _c("priority", "VARCHAR", "urgent, high, medium, low"),
                _c("status", "VARCHAR", "open, pending, resolved, closed"),
                _c("first_response_mins", "INTEGER", "Actual first response minutes"),
                _c("sla_breached", "BOOLEAN", "Whether SLA was breached"),
                _c("created_at", "TIMESTAMP", "Ticket open timestamp"),
                _c("resolved_at", "TIMESTAMP", "Resolution timestamp", nullable=True),
            ),
            ("support", "sla", "tickets"),
        ),
        TableDef(
            "ticket_messages",
            "Support & CRM",
            "Agent and customer messages on support tickets",
            (
                _c("message_id", "INTEGER", "Message ID", pk=True),
                _c("ticket_id", "INTEGER", "Parent ticket", fk=("tickets", "ticket_id")),
                _c("sender_role", "VARCHAR", "customer or agent"),
                _c("word_count", "INTEGER", "Message length"),
                _c("sent_at", "TIMESTAMP", "Message timestamp"),
            ),
            ("support", "conversation"),
        ),
        TableDef(
            "csat_surveys",
            "Support & CRM",
            "Post-resolution customer satisfaction ratings",
            (
                _c("survey_id", "INTEGER", "Survey ID", pk=True),
                _c("ticket_id", "INTEGER", "Evaluated ticket", fk=("tickets", "ticket_id")),
                _c("rating", "INTEGER", "CSAT score 1..5"),
                _c("submitted_at", "TIMESTAMP", "Survey submission time"),
            ),
            ("support", "csat", "nps"),
        ),
        TableDef(
            "knowledge_articles",
            "Support & CRM",
            "Help center documentation articles and view counts",
            (
                _c("article_id", "INTEGER", "Article ID", pk=True),
                _c("title", "VARCHAR", "Article title"),
                _c("topic", "VARCHAR", "Topic category"),
                _c("views", "INTEGER", "Total help center views"),
                _c("helpful_votes", "INTEGER", "Positive votes"),
            ),
            ("support", "docs"),
        ),
        TableDef(
            "escalation_rules",
            "Support & CRM",
            "Automated ticket escalation rules",
            (
                _c("rule_id", "INTEGER", "Rule ID", pk=True),
                _c("sla_id", "INTEGER", "Linked SLA", fk=("sla_policies", "sla_id")),
                _c("trigger_minutes", "INTEGER", "Minutes before escalation"),
                _c("escalate_to_team", "VARCHAR", "Target engineering/support queue"),
            ),
            ("support", "escalation"),
        ),
        # ==================== 7. Finance & Accounting (10) ====================
        TableDef(
            "gl_accounts",
            "Finance & Accounting",
            "General ledger chart of accounts",
            (
                _c("gl_account_id", "INTEGER", "GL account ID", pk=True),
                _c("account_code", "VARCHAR", "Chart of accounts code e.g. 4000"),
                _c("account_name", "VARCHAR", "GL account title"),
                _c("account_type", "VARCHAR", "asset, liability, equity, revenue, expense"),
            ),
            ("accounting", "ledger"),
        ),
        TableDef(
            "cost_centers",
            "Finance & Accounting",
            "Internal organizational cost centers",
            (
                _c("cost_center_id", "INTEGER", "Cost center ID", pk=True),
                _c("code", "VARCHAR", "Cost center code e.g. CC-ENG"),
                _c("name", "VARCHAR", "Cost center name"),
            ),
            ("finance", "budget"),
        ),
        TableDef(
            "vendors",
            "Finance & Accounting",
            "External SaaS, cloud, and services vendors",
            (
                _c("vendor_id", "INTEGER", "Vendor ID", pk=True),
                _c("vendor_name", "VARCHAR", "Vendor legal name"),
                _c("category", "VARCHAR", "cloud, saas, legal, marketing, logistics"),
                _c("payment_terms_days", "INTEGER", "Net payment terms e.g. 30"),
            ),
            ("ap", "procurement"),
        ),
        TableDef(
            "journal_entries",
            "Finance & Accounting",
            "Accounting journal entry headers",
            (
                _c("journal_id", "INTEGER", "Journal ID", pk=True),
                _c("entry_date", "DATE", "Accounting posting date"),
                _c("memo", "VARCHAR", "Journal description"),
                _c("status", "VARCHAR", "posted or draft"),
            ),
            ("accounting", "gl"),
        ),
        TableDef(
            "journal_lines",
            "Finance & Accounting",
            "Debit and credit postings on journal entries",
            (
                _c("journal_line_id", "INTEGER", "Journal line ID", pk=True),
                _c("journal_id", "INTEGER", "Parent journal entry", fk=("journal_entries", "journal_id")),
                _c("gl_account_id", "INTEGER", "GL account", fk=("gl_accounts", "gl_account_id")),
                _c("cost_center_id", "INTEGER", "Cost center", fk=("cost_centers", "cost_center_id")),
                _c("debit_amount", "DOUBLE", "Debit amount USD"),
                _c("credit_amount", "DOUBLE", "Credit amount USD"),
            ),
            ("accounting", "debits", "credits"),
        ),
        TableDef(
            "budgets",
            "Finance & Accounting",
            "Quarterly department/cost-center operating budgets",
            (
                _c("budget_id", "INTEGER", "Budget ID", pk=True),
                _c("cost_center_id", "INTEGER", "Cost center", fk=("cost_centers", "cost_center_id")),
                _c("fiscal_quarter", "VARCHAR", "e.g. 2026-Q1"),
                _c("allocated_amount", "DOUBLE", "Budgeted spend USD"),
            ),
            ("finance", "planning", "budget"),
        ),
        TableDef(
            "expenses",
            "Finance & Accounting",
            "Operating expenses and vendor bills",
            (
                _c("expense_id", "INTEGER", "Expense ID", pk=True),
                _c("vendor_id", "INTEGER", "Vendor", fk=("vendors", "vendor_id")),
                _c("cost_center_id", "INTEGER", "Cost center", fk=("cost_centers", "cost_center_id")),
                _c("gl_account_id", "INTEGER", "GL expense account", fk=("gl_accounts", "gl_account_id")),
                _c("amount", "DOUBLE", "Expense amount USD"),
                _c("incurred_date", "DATE", "Expense date"),
                _c("approved", "BOOLEAN", "Approval flag"),
            ),
            ("opex", "burn", "expenses"),
        ),
        TableDef(
            "purchase_orders",
            "Finance & Accounting",
            "Approved procurement purchase orders",
            (
                _c("po_id", "INTEGER", "PO ID", pk=True),
                _c("vendor_id", "INTEGER", "Vendor", fk=("vendors", "vendor_id")),
                _c("cost_center_id", "INTEGER", "Cost center", fk=("cost_centers", "cost_center_id")),
                _c("total_amount", "DOUBLE", "Committed PO value USD"),
                _c("status", "VARCHAR", "approved, fulfilled, closed"),
                _c("issued_date", "DATE", "PO issue date"),
            ),
            ("procurement", "spend"),
        ),
        TableDef(
            "payouts",
            "Finance & Accounting",
            "Marketplace/partner settlement payouts",
            (
                _c("payout_id", "INTEGER", "Payout ID", pk=True),
                _c("vendor_id", "INTEGER", "Recipient vendor", fk=("vendors", "vendor_id")),
                _c("amount", "DOUBLE", "Payout amount USD"),
                _c("status", "VARCHAR", "settled, pending, failed"),
                _c("payout_date", "DATE", "Settlement date"),
            ),
            ("treasury", "payouts"),
        ),
        TableDef(
            "fx_rates",
            "Finance & Accounting",
            "Daily foreign exchange conversion rates to USD",
            (
                _c("fx_id", "INTEGER", "FX rate ID", pk=True),
                _c("currency", "VARCHAR", "Source ISO currency"),
                _c("rate_date", "DATE", "Rate effective date"),
                _c("usd_rate", "DOUBLE", "Multiplier to convert to USD"),
            ),
            ("fx", "currency"),
        ),
        # ==================== 8. HR & Operations (10) ====================
        TableDef(
            "locations",
            "HR & Operations",
            "Office locations and remote hubs",
            (
                _c("location_id", "INTEGER", "Location ID", pk=True),
                _c("city", "VARCHAR", "Office city"),
                _c("country", "VARCHAR", "Country code"),
                _c("timezone", "VARCHAR", "IANA timezone"),
            ),
            ("hr", "offices"),
        ),
        TableDef(
            "departments",
            "HR & Operations",
            "Internal company departments",
            (
                _c("department_id", "INTEGER", "Department ID", pk=True),
                _c("department_name", "VARCHAR", "Engineering, Sales, Marketing, Support, Finance, HR"),
                _c("cost_center_id", "INTEGER", "Linked cost center", fk=("cost_centers", "cost_center_id")),
            ),
            ("hr", "headcount", "org"),
        ),
        TableDef(
            "employees",
            "HR & Operations",
            "Company employees, compensation, and department assignments",
            (
                _c("employee_id", "INTEGER", "Employee ID", pk=True),
                _c("full_name", "VARCHAR", "Employee full name", pii="name"),
                _c("work_email", "VARCHAR", "Work email address", pii="email"),
                _c("ssn_last4", "VARCHAR", "Last 4 SSN digits", pii="ssn"),
                _c("department_id", "INTEGER", "Department", fk=("departments", "department_id")),
                _c("location_id", "INTEGER", "Office location", fk=("locations", "location_id")),
                _c("title", "VARCHAR", "Job title"),
                _c("level", "VARCHAR", "IC2, IC3, Senior, Staff, Manager, Director"),
                _c("base_salary", "DOUBLE", "Annual base salary USD", pii="salary"),
                _c("hire_date", "DATE", "Start date"),
                _c("employment_status", "VARCHAR", "active, on_leave, terminated"),
            ),
            ("hr", "headcount", "payroll", "pii"),
        ),
        TableDef(
            "job_postings",
            "HR & Operations",
            "Open and filled recruiting requisitions",
            (
                _c("posting_id", "INTEGER", "Job posting ID", pk=True),
                _c("department_id", "INTEGER", "Hiring department", fk=("departments", "department_id")),
                _c("location_id", "INTEGER", "Target location", fk=("locations", "location_id")),
                _c("role_title", "VARCHAR", "Requisition title"),
                _c("status", "VARCHAR", "open, filled, paused"),
                _c("opened_date", "DATE", "Opening date"),
            ),
            ("recruiting", "hiring"),
        ),
        TableDef(
            "candidates",
            "HR & Operations",
            "Recruiting pipeline candidates",
            (
                _c("candidate_id", "INTEGER", "Candidate ID", pk=True),
                _c("posting_id", "INTEGER", "Applied requisition", fk=("job_postings", "posting_id")),
                _c("candidate_name", "VARCHAR", "Candidate name", pii="name"),
                _c("email", "VARCHAR", "Candidate email", pii="email"),
                _c("stage", "VARCHAR", "applied, screen, onsite, offer, hired, rejected"),
                _c("applied_at", "DATE", "Application date"),
            ),
            ("recruiting", "pii"),
        ),
        TableDef(
            "payroll_runs",
            "HR & Operations",
            "Bi-weekly/monthly payroll disbursements",
            (
                _c("payroll_id", "INTEGER", "Payroll run ID", pk=True),
                _c("employee_id", "INTEGER", "Paid employee", fk=("employees", "employee_id")),
                _c("pay_period", "VARCHAR", "e.g. 2026-03"),
                _c("gross_pay", "DOUBLE", "Gross period pay USD", pii="salary"),
                _c("taxes_withheld", "DOUBLE", "Tax withholdings USD"),
                _c("net_pay", "DOUBLE", "Net disbursement USD", pii="salary"),
                _c("paid_date", "DATE", "Pay date"),
            ),
            ("payroll", "compensation", "pii"),
        ),
        TableDef(
            "time_off_requests",
            "HR & Operations",
            "Employee PTO and leave requests",
            (
                _c("pto_id", "INTEGER", "Time off request ID", pk=True),
                _c("employee_id", "INTEGER", "Requesting employee", fk=("employees", "employee_id")),
                _c("leave_type", "VARCHAR", "vacation, sick, parental"),
                _c("days_requested", "DOUBLE", "Leave duration in days"),
                _c("status", "VARCHAR", "approved, pending, denied"),
                _c("start_date", "DATE", "Leave start date"),
            ),
            ("hr", "pto"),
        ),
        TableDef(
            "performance_reviews",
            "HR & Operations",
            "Semi-annual employee performance ratings",
            (
                _c("review_id", "INTEGER", "Review ID", pk=True),
                _c("employee_id", "INTEGER", "Reviewed employee", fk=("employees", "employee_id")),
                _c("review_cycle", "VARCHAR", "e.g. 2026-H1"),
                _c("rating", "DOUBLE", "Score 1.0..5.0"),
                _c("promoted", "BOOLEAN", "Promotion awarded flag"),
            ),
            ("hr", "performance"),
        ),
        TableDef(
            "okrs",
            "HR & Operations",
            "Department quarterly objectives and key results",
            (
                _c("okr_id", "INTEGER", "OKR ID", pk=True),
                _c("department_id", "INTEGER", "Owning department", fk=("departments", "department_id")),
                _c("quarter", "VARCHAR", "Target quarter e.g. 2026-Q1"),
                _c("objective", "VARCHAR", "Objective summary"),
                _c("progress_pct", "DOUBLE", "Completion percentage 0..100"),
            ),
            ("operations", "goals"),
        ),
        TableDef(
            "training_completions",
            "HR & Operations",
            "Compliance and security training completions",
            (
                _c("completion_id", "INTEGER", "Completion ID", pk=True),
                _c("employee_id", "INTEGER", "Employee", fk=("employees", "employee_id")),
                _c("course_name", "VARCHAR", "Security Awareness, GDPR, SOC2, AI Safety"),
                _c("score", "INTEGER", "Assessment score 0..100"),
                _c("completed_at", "DATE", "Completion date"),
            ),
            ("compliance", "training"),
        ),
    ]

    assert len(tables) == 80, f"Expected 80 tables, got {len(tables)}"
    return {t.name: t for t in tables}


SCHEMA_REGISTRY: dict[str, TableDef] = _build_registry()


def get_all_table_names() -> list[str]:
    """Return sorted list of all 80 table names."""
    return sorted(SCHEMA_REGISTRY.keys())


def get_table(name: str) -> TableDef | None:
    """Lookup table definition by case-insensitive name."""
    return SCHEMA_REGISTRY.get(name.lower())


def get_pii_columns() -> dict[str, dict[str, PiiType]]:
    """Return mapping of table_name -> {column_name: pii_type}."""
    return {
        t.name: t.pii_columns
        for t in SCHEMA_REGISTRY.values()
        if t.has_pii
    }
