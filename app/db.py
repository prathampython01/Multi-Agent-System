"""PostgreSQL is the transactional source of truth; seed data is idempotent."""

import json
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings

DATA = Path(__file__).resolve().parents[1] / "data"

def connect():
    """Create a PostgreSQL database connection."""

    if not get_settings().database_url:
        raise RuntimeError("DATABASE_URL is required")

    return psycopg.connect(
        get_settings().database_url.get_secret_value(),
        row_factory=dict_row,
    )


def load_json(filename):
    """Load JSON data from the application data directory."""

    path = DATA / filename

    if not path.exists():
        raise FileNotFoundError(f"Data file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)



def init():
    """Create database tables, indexes and seed initial data."""

    with connect() as c:

        # Orders table
        c.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                customer TEXT NOT NULL,
                status TEXT NOT NULL,
                amount NUMERIC(12,2) NOT NULL CHECK(amount >= 0),
                delivered BOOLEAN NOT NULL DEFAULT FALSE,
                refunded BOOLEAN NOT NULL DEFAULT FALSE
            )
        """)

        # Events table
        c.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id UUID PRIMARY KEY,
                thread_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                detail JSONB NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            )
        """)

        # Conversation messages
        c.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id UUID PRIMARY KEY,
                thread_id TEXT NOT NULL,
                role TEXT NOT NULL
                    CHECK(role IN ('user', 'assistant', 'system', 'tool')),
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            )
        """)

        # Refund requests
        c.execute("""
            CREATE TABLE IF NOT EXISTS refund_requests (
                id UUID PRIMARY KEY,
                thread_id TEXT NOT NULL,
                order_id TEXT NOT NULL REFERENCES orders(id),
                decision TEXT NOT NULL
                    CHECK(decision IN (
                        'pending',
                        'approved',
                        'rejected',
                        'already_refunded',
                        'needs_return_review'
                    )),
                amount NUMERIC(12,2) NOT NULL CHECK(amount > 0),
                created_at TIMESTAMPTZ DEFAULT now(),
                decided_at TIMESTAMPTZ
            )
        """)

        # Conversation memory
        c.execute("""
            CREATE TABLE IF NOT EXISTS memory_facts (
                thread_id TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                updated_at TIMESTAMPTZ DEFAULT now(),
                PRIMARY KEY(thread_id, key)
            )
        """)

        # Knowledge documents
        c.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            )
        """)

        # Indexes for faster retrieval
        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_thread_created
            ON messages(thread_id, created_at DESC, id DESC)
        """)

        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_thread_created
            ON events(thread_id, created_at DESC)
        """)

        c.execute("""
            CREATE INDEX IF NOT EXISTS idx_refund_order
            ON refund_requests(order_id)
        """)

        # Prevent duplicate pending refund requests.
        c.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS unique_pending_refund
            ON refund_requests(thread_id, order_id)
            WHERE decision = 'pending'
        """)

        # Seed orders (idempotent)
        for order in load_json("orders.json"):

            c.execute(
                """
                INSERT INTO orders(
                    id, customer, status, amount, delivered, refunded
                )
                VALUES(%s, %s, %s, %s, %s, %s)
                ON CONFLICT(id) DO NOTHING
                """,
                (
                    order["id"],
                    order["customer"],
                    order["status"],
                    order["amount"],
                    order["delivered"],
                    order["refunded"],
                ),
            )

        # Seed knowledge documents (idempotent)
        for document in load_json("policies.json"):

            c.execute(
                """
                INSERT INTO knowledge_documents(id, title, body)
                VALUES(%s, %s, %s)
                ON CONFLICT(id) DO NOTHING
                """,
                (
                    document["id"],
                    document["title"],
                    document["text"],
                ),
            )



def event(thread, kind, detail):
    """Record an application event."""

    if not thread or not kind:
        raise ValueError("Thread and event kind are required")

    with connect() as c:

        c.execute(
            """
            INSERT INTO events(id, thread_id, kind, detail)
            VALUES(%s, %s, %s, %s::jsonb)
            """,
            (
                uuid.uuid4(),
                thread,
                kind,
                json.dumps(detail, default=str),
            ),
        )



def message(thread, role, content):
    """Save a conversation message."""

    if not thread:
        raise ValueError("Thread ID is required")

    if role not in {"user", "assistant", "system", "tool"}:
        raise ValueError("Invalid message role")

    with connect() as c:

        c.execute(
            """
            INSERT INTO messages(id, thread_id, role, content)
            VALUES(%s, %s, %s, %s)
            """,
            (
                uuid.uuid4(),
                thread,
                role,
                content,
            ),
        )


def history(thread, limit=12):
    """Retrieve recent messages in chronological order."""

    if not thread:
        raise ValueError("Thread ID is required")

    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("Limit must be a positive integer")

    with connect() as c:

        rows = c.execute(
            """
            SELECT role, content
            FROM messages
            WHERE thread_id = %s
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """,
            (thread, limit),
        ).fetchall()

        return rows[::-1]


def policies():
    """Retrieve all knowledge documents."""

    with connect() as c:

        return c.execute("""
            SELECT id, title, body
            FROM knowledge_documents
            ORDER BY id
            """).fetchall()


def get_order(order_id):
    """Retrieve an order using its ID."""

    if not order_id:
        raise ValueError("Order ID is required")

    with connect() as c:

        return c.execute(
            """
            SELECT *
            FROM orders
            WHERE id = %s
            """,
            (order_id,),
        ).fetchone()


def refund(order_id):
    """
    Legacy direct refund operation.

    Only refunds orders that have not been delivered or refunded.
    Prefer decide_refund_request() for the normal refund workflow.
    """

    if not order_id:
        raise ValueError("Order ID is required")

    with connect() as c:

        result = c.execute(
            """
            UPDATE orders
            SET refunded = TRUE,
                status = 'Refund approved'
            WHERE id = %s
              AND refunded = FALSE
              AND delivered = FALSE
            RETURNING id
            """,
            (order_id,),
        ).fetchone()

        return result is not None


def save_fact(thread_id, key, value):
    """Insert or update a conversation memory fact."""

    if not thread_id or not key:
        raise ValueError("Thread ID and key are required")

    with connect() as c:

        c.execute(
            """
            INSERT INTO memory_facts(thread_id, key, value)
            VALUES(%s, %s, %s)

            ON CONFLICT(thread_id, key)
            DO UPDATE SET
                value = EXCLUDED.value,
                updated_at = now()
            """,
            (thread_id, key, value),
        )


def facts(thread_id):
    """Retrieve all memory facts for a conversation."""

    if not thread_id:
        raise ValueError("Thread ID is required")

    with connect() as c:

        rows = c.execute(
            """
            SELECT key, value
            FROM memory_facts
            WHERE thread_id = %s
            """,
            (thread_id,),
        ).fetchall()

        return {row["key"]: row["value"] for row in rows}


def record_refund_request(thread_id, order_id, amount):
    """Create a refund request without approving it."""

    if not thread_id or not order_id:
        raise ValueError("Thread ID and order ID are required")

    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid refund amount") from None

    if not amount.is_finite() or amount <= 0:
        raise ValueError("Refund amount must be positive and finite")

    with connect() as c:

        # Lock the order and validate the refund amount.
        order = c.execute(
            """
            SELECT id, amount, refunded
            FROM orders
            WHERE id = %s
            FOR UPDATE
            """,
            (order_id,),
        ).fetchone()

        if not order:
            raise ValueError("Order not found")

        if order["refunded"]:
            raise ValueError("Order has already been refunded")

        if amount > order["amount"]:
            raise ValueError("Refund amount exceeds order amount")

        # Insert only if a pending request does not already exist.
        result = c.execute(
            """
            INSERT INTO refund_requests(
                id, thread_id, order_id, decision, amount
            )
            VALUES(%s, %s, %s, 'pending', %s)

            ON CONFLICT(thread_id, order_id)
            WHERE decision = 'pending'
            DO NOTHING

            RETURNING id
            """,
            (
                uuid.uuid4(),
                thread_id,
                order_id,
                amount,
            ),
        ).fetchone()

        if result:
            return str(result["id"])

        # Return the existing pending request.
        existing = c.execute(
            """
            SELECT id
            FROM refund_requests
            WHERE thread_id = %s
              AND order_id = %s
              AND decision = 'pending'
            """,
            (thread_id, order_id),
        ).fetchone()

        if existing:
            return str(existing["id"])

        raise RuntimeError("Unable to create refund request")


def decide_refund_request(request_id, approved):
    """
    Approve or reject a refund request safely.

    Locks both the refund request and associated order
    to prevent conflicting concurrent modifications.
    """

    if not request_id:
        raise ValueError("Refund request ID is required")

    if not isinstance(approved, bool):
        raise ValueError("Approved must be a boolean")

    try:
        request_id = uuid.UUID(str(request_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid refund request ID") from None

    with connect() as c:

        # Lock refund request.
        req = c.execute(
            """
            SELECT *
            FROM refund_requests
            WHERE id = %s
            FOR UPDATE
            """,
            (request_id,),
        ).fetchone()

        if not req:
            raise ValueError("Unknown refund request")

        # Prevent duplicate decisions.
        if req["decision"] != "pending":
            return req["decision"]

        # Lock associated order.
        order = c.execute(
            """
            SELECT *
            FROM orders
            WHERE id = %s
            FOR UPDATE
            """,
            (req["order_id"],),
        ).fetchone()

        if not order:
            raise ValueError("Order not found")

        # Determine refund outcome.
        if not approved:

            outcome = "rejected"

        elif order["refunded"]:

            outcome = "already_refunded"

        elif order["delivered"]:

            # Requires a separate return-review process.
            outcome = "needs_return_review"

        else:

            # Approve refund.
            c.execute(
                """
                UPDATE orders
                SET refunded = TRUE,
                    status = 'Refund approved'
                WHERE id = %s
                """,
                (req["order_id"],),
            )

            outcome = "approved"

        # Save final decision.
        c.execute(
            """
            UPDATE refund_requests
            SET decision = %s,
                decided_at = now()
            WHERE id = %s
            """,
            (outcome, request_id),
        )

        return outcome
