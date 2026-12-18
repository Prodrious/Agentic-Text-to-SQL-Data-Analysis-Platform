"""Deterministic DuckDB warehouse creator and 80-table data seeder."""

from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from agentic_sql.warehouse.schema_registry import SCHEMA_REGISTRY, TableDef


def _topological_tables() -> list[TableDef]:
    """Order tables so referenced parent tables are created before child tables."""
    remaining = dict(SCHEMA_REGISTRY)
    ordered: list[TableDef] = []
    placed: set[str] = set()

    while remaining:
        progressed = False
        for name in list(remaining.keys()):
            tbl = remaining[name]
            deps = {fk_tbl for _, fk_tbl, _ in tbl.foreign_keys if fk_tbl != name}
            if deps.issubset(placed):
                ordered.append(tbl)
                placed.add(name)
                del remaining[name]
                progressed = True
        if not progressed:
            # Break any cycle gracefully
            name, tbl = next(iter(remaining.items()))
            ordered.append(tbl)
            placed.add(name)
            del remaining[name]
    return ordered


def _create_table_ddl(table: TableDef) -> str:
    col_defs: list[str] = []
    for col in table.columns:
        parts = [col.name, col.data_type]
        if col.primary_key:
            parts.append("PRIMARY KEY")
        col_defs.append(" ".join(parts))
    return f"CREATE TABLE IF NOT EXISTS {table.name} (\n  " + ",\n  ".join(col_defs) + "\n);"


def _insert_rows(conn: duckdb.DuckDBPyConnection, table_name: str, rows: list[tuple[Any, ...]]) -> None:
    if not rows:
        return
    placeholders = ", ".join(["?"] * len(rows[0]))
    conn.executemany(f"INSERT INTO {table_name} VALUES ({placeholders})", rows)


def seed_database(db_path: Path | str, *, force: bool = False) -> Path:
    """Create and seed all 80 tables in DuckDB deterministically."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if force and path.exists():
        path.unlink()

    conn = duckdb.connect(str(path))
    try:
        ordered = _topological_tables()
        for tbl in ordered:
            conn.execute(_create_table_ddl(tbl))

        existing = conn.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchone()[0]
        has_rows = conn.execute("SELECT COUNT(*) FROM organizations").fetchone()[0] > 0
        if existing == 80 and has_rows and not force:
            return path

        rng = random.Random(42)
        base_dt = datetime(2025, 10, 1, 9, 0, 0)
        base_date = date(2025, 10, 1)

        def dt(days_offset: int, hours: int = 0) -> datetime:
            return base_dt + timedelta(days=days_offset, hours=hours)

        def d(days_offset: int) -> date:
            return base_date + timedelta(days=days_offset)

        # ---- 1. Core & Identity ----
        industries = ["SaaS", "Retail", "FinTech", "Healthcare", "Logistics"]
        tiers = ["enterprise", "mid_market", "smb"]
        countries = ["US", "GB", "DE", "CA", "SG", "IN", "AU"]
        regions = ["NA", "EMEA", "APAC", "LATAM"]

        orgs = [
            (i, f"Org_{i:02d}_{rng.choice(['Labs', 'Corp', 'Systems', 'Cloud'])}", rng.choice(industries), tiers[i % 3], countries[i % len(countries)], dt(i))
            for i in range(1, 21)
        ]
        _insert_rows(conn, "organizations", orgs)

        accounts = [
            (i, ((i - 1) % 20) + 1, f"Account_{i:03d}", rng.choices(["active", "suspended", "churned"], weights=[82, 8, 10])[0], regions[i % 4], dt(i % 60))
            for i in range(1, 41)
        ]
        _insert_rows(conn, "accounts", accounts)

        first_names = ["Aarav", "Maya", "Liam", "Sofia", "Noah", "Priya", "Ethan", "Elena", "Lucas", "Zara"]
        last_names = ["Patel", "Chen", "Smith", "Garcia", "Kim", "Muller", "Singh", "Brown", "Silva", "Tan"]
        channels = ["organic", "paid", "referral"]
        users = []
        for i in range(1, 121):
            fn, ln = first_names[i % 10], last_names[(i * 3) % 10]
            users.append((
                i,
                ((i - 1) % 40) + 1,
                f"{fn} {ln}",
                f"{fn.lower()}.{ln.lower()}{i}@example.com",
                f"+1-555-{100 + (i % 900):03d}-{1000 + (i * 7 % 9000):04d}",
                countries[i % len(countries)],
                channels[i % 3],
                i % 15 != 0,
                dt(i % 120),
            ))
        _insert_rows(conn, "users", users)

        teams = [
            (i, ((i - 1) % 20) + 1, f"Team_{rng.choice(['Data', 'Growth', 'Platform', 'RevOps'])}_{i}", dt(i))
            for i in range(1, 31)
        ]
        _insert_rows(conn, "teams", teams)

        roles = [
            (1, "admin", "Full administrative access"),
            (2, "analyst", "Read and analytical query access"),
            (3, "viewer", "Dashboard read-only access"),
            (4, "billing", "Billing and invoice management"),
        ]
        _insert_rows(conn, "roles", roles)

        permissions = [
            (1, "query.execute", "warehouse"),
            (2, "schema.read", "catalog"),
            (3, "billing.read", "billing"),
            (4, "admin.users", "identity"),
        ]
        _insert_rows(conn, "permissions", permissions)

        user_roles = [
            (i, ((i - 1) % 120) + 1, ((i - 1) % 4) + 1, ((i - 1) % 30) + 1, dt(i % 90))
            for i in range(1, 121)
        ]
        _insert_rows(conn, "user_roles", user_roles)

        sessions = [
            (i, ((i - 1) % 120) + 1, f"192.168.{i % 250}.{(i * 13) % 250}", rng.choice(["web", "ios", "android", "api"]), dt(i % 180, i % 12), dt(i % 180, (i % 12) + 2))
            for i in range(1, 151)
        ]
        _insert_rows(conn, "sessions", sessions)

        audit_logs = [
            (i, ((i - 1) % 120) + 1, ((i - 1) % 20) + 1, rng.choice(["login", "export", "query", "role_change"]), rng.choice(["orders", "users", "invoices"]), "success" if i % 19 != 0 else "denied", dt(i % 180))
            for i in range(1, 101)
        ]
        _insert_rows(conn, "audit_logs", audit_logs)

        api_keys = [
            (i, ((i - 1) % 40) + 1, f"ak_live_{i:04d}", hashlib.sha256(f"secret_{i}".encode()).hexdigest(), i % 11 == 0, dt(i % 120))
            for i in range(1, 51)
        ]
        _insert_rows(conn, "api_keys", api_keys)

        # ---- 2. E-Commerce & Catalog ----
        categories = [
            (1, "Cloud Hardware", "Electronics"),
            (2, "Analytics Software", "Software"),
            (3, "Developer Gear", "Accessories"),
            (4, "Networking", "Infrastructure"),
            (5, "Smart Office", "Workplace"),
            (6, "Security Keys", "Security"),
        ]
        _insert_rows(conn, "categories", categories)

        brands = [
            (1, "ApexTech", "US"),
            (2, "NordicCore", "DE"),
            (3, "VeloData", "GB"),
            (4, "KiteWorks", "SG"),
            (5, "PulseIO", "CA"),
        ]
        _insert_rows(conn, "brands", brands)

        suppliers = [
            (i, f"Supplier_{i}_{rng.choice(['Global', 'Direct', 'Supply'])}", f"ops@supplier{i}.example.com", 3 + (i % 14), round(0.82 + (i % 17) * 0.01, 2))
            for i in range(1, 16)
        ]
        _insert_rows(conn, "suppliers", suppliers)

        products = []
        for i in range(1, 61):
            cost = round(15.0 + (i * 7.5) % 250.0, 2)
            price = round(cost * rng.uniform(1.35, 2.2), 2)
            products.append((
                i,
                f"SKU-{1000 + i}",
                f"Enterprise Product {i:02d}",
                ((i - 1) % 6) + 1,
                ((i - 1) % 5) + 1,
                ((i - 1) % 15) + 1,
                cost,
                price,
                i % 20 != 0,
            ))
        _insert_rows(conn, "products", products)

        warehouses = [
            (1, "WH-US-EAST", "NA", "Newark", 50000),
            (2, "WH-US-WEST", "NA", "Reno", 45000),
            (3, "WH-EU-CENT", "EMEA", "Frankfurt", 40000),
            (4, "WH-AP-SG", "APAC", "Singapore", 35000),
        ]
        _insert_rows(conn, "warehouses", warehouses)

        inv_levels = [
            (i, ((i - 1) % 60) + 1, ((i - 1) % 4) + 1, 20 + (i * 11) % 300, (i * 3) % 25, 40, dt(180))
            for i in range(1, 121)
        ]
        _insert_rows(conn, "inventory_levels", inv_levels)

        inv_movements = [
            (i, ((i - 1) % 60) + 1, ((i - 1) % 4) + 1, rng.choice(["inbound", "outbound", "adjustment", "return"]), rng.randint(-20, 50), dt(i % 180))
            for i in range(1, 151)
        ]
        _insert_rows(conn, "inventory_movements", inv_movements)

        price_books = [
            (i, ((i - 1) % 60) + 1, regions[i % 4], "USD" if i % 4 == 0 else "EUR", round(products[(i - 1) % 60][7] * 0.95, 2), d(0))
            for i in range(1, 61)
        ]
        _insert_rows(conn, "price_books", price_books)

        discounts = [
            (i, f"Promo_Cat_{i}", ((i - 1) % 6) + 1, float(5 + (i * 5) % 25), d(10 * i), d(10 * i + 30))
            for i in range(1, 13)
        ]
        _insert_rows(conn, "discounts", discounts)

        bundles = [
            (i, f"Starter Bundle {i}", i, (i % 60) + 1, round(products[i - 1][7] + products[i % 60][7] * 0.85, 2))
            for i in range(1, 21)
        ]
        _insert_rows(conn, "bundles", bundles)

        # ---- 3. Orders & Fulfillment ----
        orders = []
        order_statuses = ["completed", "shipped", "processing", "cancelled", "refunded"]
        for i in range(1, 241):
            uid = ((i - 1) % 120) + 1
            aid = ((uid - 1) % 40) + 1
            status = rng.choices(order_statuses, weights=[60, 18, 10, 7, 5])[0]
            gross = round(rng.uniform(45.0, 1200.0), 2)
            disc = round(gross * rng.choice([0.0, 0.05, 0.1, 0.15]), 2)
            tax = round((gross - disc) * 0.08, 2)
            net = round(gross - disc + tax, 2)
            day_offset = (i * 210) // 240  # Spans Oct 2025 -> May 2026
            orders.append((i, uid, aid, status, "USD", gross, disc, tax, net, f"{100 + i} Market St, Suite {i % 20}", dt(day_offset, i % 10)))
        _insert_rows(conn, "orders", orders)

        order_items = []
        oi_id = 1
        for o in orders:
            oid = o[0]
            for _ in range(rng.randint(1, 3)):
                pid = rng.randint(1, 60)
                qty = rng.randint(1, 4)
                uprice = products[pid - 1][7]
                order_items.append((oi_id, oid, pid, rng.randint(1, 4), qty, uprice, round(qty * uprice, 2)))
                oi_id += 1
        _insert_rows(conn, "order_items", order_items)

        carts = [
            (i, ((i - 1) % 120) + 1, rng.choice(["active", "converted", "abandoned"]), dt(i % 180), dt((i % 180) + 1))
            for i in range(1, 101)
        ]
        _insert_rows(conn, "carts", carts)

        cart_items = [
            (i, ((i - 1) % 100) + 1, ((i * 3) % 60) + 1, (i % 3) + 1, dt(i % 180))
            for i in range(1, 151)
        ]
        _insert_rows(conn, "cart_items", cart_items)

        payments = [
            (i, i, rng.choice(["stripe", "adyen", "paypal", "ach"]), "failed" if orders[i - 1][3] == "cancelled" else "captured", orders[i - 1][8], orders[i - 1][10])
            for i in range(1, 241)
        ]
        _insert_rows(conn, "payments", payments)

        refund_orders = [o for o in orders if o[3] == "refunded"]
        refunds = [
            (idx, o[0], o[0], rng.choice(["damaged", "late_delivery", "customer_remorse", "billing_error"]), round(o[8], 2), o[10] + timedelta(days=3))
            for idx, o in enumerate(refund_orders, start=1)
        ]
        _insert_rows(conn, "refunds", refunds)

        carriers = [
            (1, "UPS", "ground", 9.50),
            (2, "FedEx", "two_day", 16.00),
            (3, "DHL", "overnight", 24.50),
            (4, "USPS", "ground", 7.25),
        ]
        _insert_rows(conn, "carriers", carriers)

        shipments = []
        for i in range(1, 181):
            shipped = dt(i % 200)
            delivered = shipped + timedelta(days=rng.randint(1, 5)) if i % 10 != 0 else None
            shipments.append((i, i, ((i - 1) % 4) + 1, ((i - 1) % 4) + 1, f"TRK{100000 + i}", round(rng.uniform(7.0, 28.0), 2), shipped, delivered))
        _insert_rows(conn, "shipments", shipments)

        delivery_events = [
            (i, ((i - 1) % 180) + 1, rng.choice(["label_created", "in_transit", "out_for_delivery", "delivered", "exception"]), rng.choice(["Newark", "Chicago", "Dallas", "Frankfurt", "Singapore"]), dt(i % 200))
            for i in range(1, 201)
        ]
        _insert_rows(conn, "delivery_events", delivery_events)

        returns = [
            (i, ((i * 5) % len(order_items)) + 1, rng.choice(["defective", "wrong_size", "not_as_described"]), rng.choice(["unopened", "used", "damaged"]), dt(10 + i * 3))
            for i in range(1, 31)
        ]
        _insert_rows(conn, "returns", returns)

        # ---- 4. Subscriptions & Billing ----
        plans = [
            (1, "Starter", "monthly", 49.0, 5),
            (2, "Growth", "monthly", 199.0, 20),
            (3, "Enterprise", "annual", 799.0, 100),
            (4, "Scale", "monthly", 399.0, 50),
        ]
        _insert_rows(conn, "plans", plans)

        subscriptions = []
        for i in range(1, 61):
            plan_id = ((i - 1) % 4) + 1
            status = rng.choices(["active", "trialing", "past_due", "cancelled"], weights=[72, 10, 8, 10])[0]
            seats = plans[plan_id - 1][4] + (i % 10)
            mrr = round(plans[plan_id - 1][3] * (1.0 + (i % 5) * 0.1), 2)
            start = d((i * 2) % 90)
            cancel = start + timedelta(days=45) if status == "cancelled" else None
            subscriptions.append((i, ((i - 1) % 40) + 1, plan_id, status, seats, mrr, start, cancel))
        _insert_rows(conn, "subscriptions", subscriptions)

        billing_cycles = [
            (i, ((i - 1) % 60) + 1, d((i % 6) * 30), d((i % 6) * 30 + 29), "invoiced")
            for i in range(1, 121)
        ]
        _insert_rows(conn, "billing_cycles", billing_cycles)

        invoices = []
        for i in range(1, 121):
            sub = subscriptions[(i - 1) % 60]
            sub_amt = sub[5]
            tax = round(sub_amt * 0.08, 2)
            tot = round(sub_amt + tax, 2)
            inv_status = rng.choices(["paid", "open", "overdue", "void"], weights=[75, 12, 10, 3])[0]
            issued = d(30 + (i % 180))
            paid = issued + timedelta(days=4) if inv_status == "paid" else None
            invoices.append((i, sub[1], sub[0], inv_status, sub_amt, tax, tot, issued, paid))
        _insert_rows(conn, "invoices", invoices)

        invoice_lines = [
            (i, ((i - 1) % 120) + 1, f"Subscription charge line {i}", rng.choice(["base_plan", "overage", "addon"]), round(invoices[(i - 1) % 120][4], 2))
            for i in range(1, 121)
        ]
        _insert_rows(conn, "invoice_lines", invoice_lines)

        usage_events = [
            (i, ((i - 1) % 40) + 1, ((i - 1) % 60) + 1, rng.choice(["api_calls", "storage_gb", "compute_hours"]), round(rng.uniform(10.0, 5000.0), 2), dt(i % 200))
            for i in range(1, 181)
        ]
        _insert_rows(conn, "usage_events", usage_events)

        credit_notes = [
            (i, ((i * 7) % 120) + 1, round(rng.uniform(15.0, 120.0), 2), rng.choice(["sla_credit", "overcharge", "goodwill"]), d(60 + i * 5))
            for i in range(1, 21)
        ]
        _insert_rows(conn, "credit_notes", credit_notes)

        tax_rates = [
            (1, "US", "CA", 8.25),
            (2, "US", "NY", 8.875),
            (3, "GB", "UK", 20.0),
            (4, "DE", "EU", 19.0),
            (5, "SG", "APAC", 9.0),
        ]
        _insert_rows(conn, "tax_rates", tax_rates)

        payment_methods = [
            (i, i, rng.choice(["card", "ach", "wire"]), f"{1000 + (i * 73) % 9000}", True)
            for i in range(1, 41)
        ]
        _insert_rows(conn, "payment_methods", payment_methods)

        dunning_events = [
            (i, ((i * 9) % 120) + 1, (i % 3) + 1, rng.choice(["recovered", "failed", "escalated"]), dt(90 + i * 4))
            for i in range(1, 25)
        ]
        _insert_rows(conn, "dunning_events", dunning_events)

        # ---- 5. Marketing & Attribution ----
        campaigns = [
            (i, f"Campaign_{i}_{rng.choice(['Spring', 'Q1', 'Enterprise', 'Launch'])}", rng.choice(["paid_search", "paid_social", "email", "content", "events"]), round(5000.0 + i * 1500.0, 2), d(0), d(180))
            for i in range(1, 16)
        ]
        _insert_rows(conn, "campaigns", campaigns)

        ad_groups = [
            (i, ((i - 1) % 15) + 1, f"AdGroup_{i}", rng.choice(["DataLeaders", "CFOs", "EcommerceOps", "Developers"]))
            for i in range(1, 31)
        ]
        _insert_rows(conn, "ad_groups", ad_groups)

        creatives = [
            (i, ((i - 1) % 30) + 1, rng.choice(["video", "carousel", "banner", "text"]), f"Ship Analytics 10x Faster #{i}")
            for i in range(1, 41)
        ]
        _insert_rows(conn, "creatives", creatives)

        ad_spend_daily = [
            (i, ((i - 1) % 15) + 1, d(i % 180), rng.randint(1000, 50000), rng.randint(40, 1800), round(rng.uniform(120.0, 1400.0), 2))
            for i in range(1, 181)
        ]
        _insert_rows(conn, "ad_spend_daily", ad_spend_daily)

        web_sessions = [
            (i, ((i - 1) % 120) + 1 if i % 3 != 0 else None, ((i - 1) % 15) + 1, rng.choice(["google", "linkedin", "direct", "newsletter"]), rng.choice(["desktop", "mobile", "tablet"]), dt(i % 180))
            for i in range(1, 201)
        ]
        _insert_rows(conn, "web_sessions", web_sessions)

        page_views = [
            (i, ((i - 1) % 200) + 1, rng.choice(["/", "/pricing", "/docs", "/demo", "/checkout"]), rng.randint(10, 420), dt(i % 180))
            for i in range(1, 251)
        ]
        _insert_rows(conn, "page_views", page_views)

        attribution_touches = [
            (i, orders[i - 1][1], ((i - 1) % 15) + 1, i, round(rng.choice([0.5, 1.0, 0.4, 0.6]), 2), orders[i - 1][10] - timedelta(days=2))
            for i in range(1, 121)
        ]
        _insert_rows(conn, "attribution_touches", attribution_touches)

        email_sends = [
            (i, ((i - 1) % 15) + 1, ((i - 1) % 120) + 1, i % 2 == 0, i % 5 == 0, dt(i % 180))
            for i in range(1, 151)
        ]
        _insert_rows(conn, "email_sends", email_sends)

        promo_codes = [
            (i, f"SAVE{10 + i}", ((i - 1) % 15) + 1, float(10 + i * 5), rng.randint(5, 80))
            for i in range(1, 16)
        ]
        _insert_rows(conn, "promo_codes", promo_codes)

        referrals = [
            (i, ((i - 1) % 60) + 1, 60 + ((i - 1) % 60) + 1, 50.0, dt(i * 4))
            for i in range(1, 31)
        ]
        _insert_rows(conn, "referrals", referrals)

        # ---- 6. Support & CRM ----
        pipeline_stages = [
            (1, "Discovery", 1, 0.15),
            (2, "Qualification", 2, 0.30),
            (3, "Proposal", 3, 0.55),
            (4, "Negotiation", 4, 0.75),
            (5, "Closed Won", 5, 1.00),
            (6, "Closed Lost", 6, 0.00),
        ]
        _insert_rows(conn, "pipeline_stages", pipeline_stages)

        leads = [
            (i, ((i - 1) % 15) + 1, f"Prospect {i}", f"prospect{i}@company{i}.example.com", f"Company_{i}", rng.choice(["new", "qualified", "converted", "disqualified"]), dt(i % 150))
            for i in range(1, 81)
        ]
        _insert_rows(conn, "leads", leads)

        opportunities = []
        for i in range(1, 61):
            st_id = ((i - 1) % 6) + 1
            opportunities.append((i, ((i - 1) % 40) + 1, st_id, rng.choice(["Alex Rivera", "Jordan Lee", "Samira Khan", "Chris Park"]), round(rng.uniform(12000.0, 150000.0), 2), d(45 + i * 2), st_id == 5))
        _insert_rows(conn, "opportunities", opportunities)

        activities = [
            (i, ((i - 1) % 60) + 1, rng.choice(["call", "demo", "email", "executive_review"]), rng.choice(["completed", "no_show", "rescheduled"]), dt(i % 160))
            for i in range(1, 121)
        ]
        _insert_rows(conn, "activities", activities)

        sla_policies = [
            (1, "Enterprise P1", "urgent", 15, 4),
            (2, "Enterprise P2", "high", 60, 12),
            (3, "Standard P3", "medium", 240, 24),
            (4, "Low Priority", "low", 480, 72),
        ]
        _insert_rows(conn, "sla_policies", sla_policies)

        tickets = []
        for i in range(1, 141):
            sla_id = ((i - 1) % 4) + 1
            target = sla_policies[sla_id - 1][3]
            actual = int(target * rng.uniform(0.3, 1.4))
            breached = actual > target
            created = dt(i % 180)
            status = rng.choices(["resolved", "closed", "open", "pending"], weights=[45, 35, 12, 8])[0]
            resolved = created + timedelta(hours=rng.randint(1, 48)) if status in {"resolved", "closed"} else None
            tickets.append((i, ((i - 1) % 40) + 1, ((i - 1) % 120) + 1, sla_id, rng.choice(["billing", "bug", "access", "integration", "shipping"]), sla_policies[sla_id - 1][2], status, actual, breached, created, resolved))
        _insert_rows(conn, "tickets", tickets)

        ticket_messages = [
            (i, ((i - 1) % 140) + 1, "customer" if i % 2 == 1 else "agent", rng.randint(15, 180), dt(i % 180))
            for i in range(1, 221)
        ]
        _insert_rows(conn, "ticket_messages", ticket_messages)

        csat_surveys = [
            (i, i, rng.choices([1, 2, 3, 4, 5], weights=[4, 6, 15, 35, 40])[0], dt(i % 180, 5))
            for i in range(1, 91)
        ]
        _insert_rows(conn, "csat_surveys", csat_surveys)

        knowledge_articles = [
            (i, f"How to configure module {i}", rng.choice(["SQL", "Billing", "SSO", "Shipping", "API"]), rng.randint(100, 12000), rng.randint(10, 900))
            for i in range(1, 26)
        ]
        _insert_rows(conn, "knowledge_articles", knowledge_articles)

        escalation_rules = [
            (1, 1, 15, "OnCall-SRE"),
            (2, 2, 60, "Tier2-Support"),
            (3, 3, 240, "Support-General"),
        ]
        _insert_rows(conn, "escalation_rules", escalation_rules)

        # ---- 7. Finance & Accounting ----
        gl_accounts = [
            (1, "1000", "Cash & Equivalents", "asset"),
            (2, "1200", "Accounts Receivable", "asset"),
            (3, "4000", "Product Revenue", "revenue"),
            (4, "4100", "Subscription Revenue", "revenue"),
            (5, "5000", "Cost of Goods Sold", "expense"),
            (6, "6100", "Cloud Infrastructure", "expense"),
            (7, "6200", "Sales & Marketing", "expense"),
            (8, "6300", "Payroll & Benefits", "expense"),
        ]
        _insert_rows(conn, "gl_accounts", gl_accounts)

        cost_centers = [
            (1, "CC-ENG", "Engineering"),
            (2, "CC-SLS", "Sales"),
            (3, "CC-MKT", "Marketing"),
            (4, "CC-SUP", "Support"),
            (5, "CC-FIN", "Finance"),
            (6, "CC-HR", "Human Resources"),
        ]
        _insert_rows(conn, "cost_centers", cost_centers)

        vendors = [
            (i, f"Vendor_{i}_{rng.choice(['Cloud', 'Data', 'Freight', 'Advisory'])}", rng.choice(["cloud", "saas", "legal", "marketing", "logistics"]), 30 if i % 2 == 0 else 45)
            for i in range(1, 21)
        ]
        _insert_rows(conn, "vendors", vendors)

        journal_entries = [
            (i, d(i * 2), f"Monthly accrual #{i}", "posted" if i % 15 != 0 else "draft")
            for i in range(1, 81)
        ]
        _insert_rows(conn, "journal_entries", journal_entries)

        journal_lines = []
        jl_id = 1
        for je_id in range(1, 81):
            amt = round(rng.uniform(500.0, 25000.0), 2)
            cc = ((je_id - 1) % 6) + 1
            journal_lines.append((jl_id, je_id, 1, cc, amt, 0.0))
            journal_lines.append((jl_id + 1, je_id, 4, cc, 0.0, amt))
            jl_id += 2
        _insert_rows(conn, "journal_lines", journal_lines)

        budgets = []
        b_id = 1
        for q in ["2025-Q4", "2026-Q1", "2026-Q2"]:
            for cc in range(1, 7):
                budgets.append((b_id, cc, q, round(80000.0 + cc * 25000.0, 2)))
                b_id += 1
        _insert_rows(conn, "budgets", budgets)

        expenses = [
            (i, ((i - 1) % 20) + 1, ((i - 1) % 6) + 1, 5 + (i % 4), round(rng.uniform(250.0, 18000.0), 2), d(i * 2 % 200), i % 12 != 0)
            for i in range(1, 121)
        ]
        _insert_rows(conn, "expenses", expenses)

        purchase_orders = [
            (i, ((i - 1) % 20) + 1, ((i - 1) % 6) + 1, round(rng.uniform(2000.0, 45000.0), 2), rng.choice(["approved", "fulfilled", "closed"]), d(i * 3 % 180))
            for i in range(1, 51)
        ]
        _insert_rows(conn, "purchase_orders", purchase_orders)

        payouts = [
            (i, ((i - 1) % 20) + 1, round(rng.uniform(1000.0, 15000.0), 2), rng.choices(["settled", "pending", "failed"], weights=[85, 10, 5])[0], d(i * 4 % 180))
            for i in range(1, 51)
        ]
        _insert_rows(conn, "payouts", payouts)

        fx_rates = [
            (1, "USD", d(0), 1.0),
            (2, "EUR", d(0), 1.09),
            (3, "GBP", d(0), 1.27),
            (4, "CAD", d(0), 0.74),
            (5, "SGD", d(0), 0.75),
        ]
        _insert_rows(conn, "fx_rates", fx_rates)

        # ---- 8. HR & Operations ----
        locations = [
            (1, "San Francisco", "US", "America/Los_Angeles"),
            (2, "New York", "US", "America/New_York"),
            (3, "London", "GB", "Europe/London"),
            (4, "Bengaluru", "IN", "Asia/Kolkata"),
            (5, "Singapore", "SG", "Asia/Singapore"),
        ]
        _insert_rows(conn, "locations", locations)

        departments = [
            (1, "Engineering", 1),
            (2, "Sales", 2),
            (3, "Marketing", 3),
            (4, "Support", 4),
            (5, "Finance", 5),
            (6, "HR", 6),
        ]
        _insert_rows(conn, "departments", departments)

        levels = ["IC2", "IC3", "Senior", "Staff", "Manager", "Director"]
        employees = []
        for i in range(1, 81):
            fn, ln = first_names[i % 10], last_names[(i * 7) % 10]
            dept = ((i - 1) % 6) + 1
            lvl = levels[i % 6]
            sal = round(85000.0 + (i % 6) * 28000.0 + rng.uniform(0, 12000.0), 2)
            employees.append((
                i,
                f"{fn} {ln}",
                f"{fn.lower()}.{ln.lower()}{i}@company.internal",
                f"{1000 + (i * 111) % 9000}",
                dept,
                ((i - 1) % 5) + 1,
                f"{lvl} {departments[dept - 1][1]} Specialist",
                lvl,
                sal,
                d(-365 + i * 3),
                "active" if i % 16 != 0 else "on_leave",
            ))
        _insert_rows(conn, "employees", employees)

        job_postings = [
            (i, ((i - 1) % 6) + 1, ((i - 1) % 5) + 1, f"Senior {departments[(i - 1) % 6][1]} Engineer", rng.choice(["open", "filled", "paused"]), d(i * 5 % 150))
            for i in range(1, 25)
        ]
        _insert_rows(conn, "job_postings", job_postings)

        candidates = [
            (i, ((i - 1) % 24) + 1, f"Candidate {i}", f"cand{i}@mail.example.com", rng.choice(["applied", "screen", "onsite", "offer", "hired", "rejected"]), d(i * 2 % 180))
            for i in range(1, 81)
        ]
        _insert_rows(conn, "candidates", candidates)

        payroll_runs = []
        pr_id = 1
        for period in ["2026-01", "2026-02", "2026-03"]:
            for emp in employees:
                gross_mo = round(emp[8] / 12.0, 2)
                tax = round(gross_mo * 0.24, 2)
                payroll_runs.append((pr_id, emp[0], period, gross_mo, tax, round(gross_mo - tax, 2), d(120 + pr_id % 60)))
                pr_id += 1
        _insert_rows(conn, "payroll_runs", payroll_runs)

        time_off_requests = [
            (i, ((i - 1) % 80) + 1, rng.choice(["vacation", "sick", "parental"]), float((i % 5) + 1), rng.choice(["approved", "pending", "denied"]), d(60 + i * 2))
            for i in range(1, 61)
        ]
        _insert_rows(conn, "time_off_requests", time_off_requests)

        performance_reviews = [
            (i, i, "2026-H1", round(rng.uniform(2.8, 5.0), 2), i % 5 == 0)
            for i in range(1, 81)
        ]
        _insert_rows(conn, "performance_reviews", performance_reviews)

        okrs = [
            (i, ((i - 1) % 6) + 1, rng.choice(["2026-Q1", "2026-Q2"]), f"Deliver key milestone #{i}", round(rng.uniform(40.0, 100.0), 1))
            for i in range(1, 25)
        ]
        _insert_rows(conn, "okrs", okrs)

        training_completions = [
            (i, ((i - 1) % 80) + 1, rng.choice(["Security Awareness", "GDPR", "SOC2", "AI Safety"]), rng.randint(80, 100), d(30 + i % 150))
            for i in range(1, 101)
        ]
        _insert_rows(conn, "training_completions", training_completions)

        conn.commit()
        return path
    finally:
        conn.close()


def ensure_warehouse(db_path: Path | str) -> Path:
    """Idempotently ensure the 80-table DuckDB warehouse exists and is seeded."""
    return seed_database(db_path, force=False)
