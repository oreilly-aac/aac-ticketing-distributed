"""ticket-creation-service: create a ticket (stage 2 of the ticket lifecycle).

The ticket record is written to customer-db, then "ticket created" is published to the broker
for the Ticketing domain. No direct call to any Ticketing service, no access to ticketing-db."""

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from . import broker, config, db, observability

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ticket-creation-service")

observability.setup_tracing(config.SERVICE_NAME)

STATUS_CREATED = "CREATED"


class TicketRequest(BaseModel):
    customer_id: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=1, max_length=2000)
    location: str | None = Field(default=None, max_length=120)


class Ticket(BaseModel):
    ticket_key: str
    customer_id: str
    description: str
    location: str
    status: str
    created_at: str


COLUMNS = "ticket_key, customer_id, description, location, status, created_at"


def new_ticket_key() -> str:
    """The shared ticket key: a short UUID minted once here and carried into the Ticketing domain."""
    return uuid.uuid4().hex[:8]


def default_location(customer: dict) -> str:
    """A ticket's location defaults to the customer's city and state, as "City, ST"."""
    return f"{customer['city']}, {customer['state']}"


def row_to_ticket(row) -> dict:
    ticket_key, customer_id, description, location, status, created_at = row
    return {"ticket_key": ticket_key, "customer_id": customer_id, "description": description,
            "location": location, "status": status, "created_at": created_at.isoformat()}


publisher = broker.Publisher()


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.ensure_schema()
    publisher.start()
    yield


app = FastAPI(title="ticket-creation-service", lifespan=lifespan)
observability.instrument(app)


@app.get("/actuator/health")
@app.get("/actuator/health/liveness")
def liveness():
    return {"status": "UP"}


@app.get("/actuator/health/readiness")
def readiness(response: Response):
    if db.ping():
        return {"status": "UP", "components": {"db": {"status": "UP"},
                                               "broker": {"status": "UP" if publisher.is_connected() else "IDLE"}}}
    response.status_code = 503
    return {"status": "OUT_OF_SERVICE", "components": {"db": {"status": "DOWN"}}}


def load_customer(conn, customer_id: str) -> dict | None:
    row = conn.execute("SELECT id, name, city, state, email FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if row is None:
        return None
    return {"id": row[0], "name": row[1], "city": row[2], "state": row[3], "email": row[4]}


@app.post("/tickets", status_code=201, response_model=Ticket)
def create_ticket(req: TicketRequest):
    ticket_key = new_ticket_key()
    with db.pool().connection() as conn:
        customer = load_customer(conn, req.customer_id)
        if customer is None:
            raise HTTPException(status_code=404, detail="customer not found")
        location = (req.location or "").strip() or default_location(customer)
        row = conn.execute(
            f"INSERT INTO tickets (ticket_key, customer_id, description, location, status) "
            f"VALUES (%s, %s, %s, %s, %s) RETURNING {COLUMNS}",
            (ticket_key, customer["id"], req.description.strip(), location, STATUS_CREATED),
        ).fetchone()
    ticket = row_to_ticket(row)
    # Publish inside the request span: the pika instrumentation injects this trace's context.
    publisher.publish(broker.TICKET_CREATED, broker.ticket_created_payload(ticket, customer), message_id=ticket_key)
    log.info("Created ticket %s for customer %s at %s; published ticket.created", ticket_key, customer["id"], location)
    return ticket


@app.get("/tickets", response_model=list[Ticket])
def list_tickets(customer_id: str | None = None):
    with db.pool().connection() as conn:
        if customer_id:
            rows = conn.execute(f"SELECT {COLUMNS} FROM tickets WHERE customer_id = %s ORDER BY created_at DESC",
                                (customer_id,)).fetchall()
        else:
            rows = conn.execute(f"SELECT {COLUMNS} FROM tickets ORDER BY created_at DESC").fetchall()
    return [row_to_ticket(r) for r in rows]


@app.get("/tickets/{ticket_key}", response_model=Ticket)
def get_ticket(ticket_key: str):
    with db.pool().connection() as conn:
        row = conn.execute(f"SELECT {COLUMNS} FROM tickets WHERE ticket_key = %s", (ticket_key,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    return row_to_ticket(row)
