"""registration-service: register a customer (stage 1 of the ticket lifecycle)."""

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

from . import config, db, observability

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("registration-service")

observability.setup_tracing(config.SERVICE_NAME)


class RegistrationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=80)
    state: str = Field(min_length=1, max_length=40)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=200)


class Customer(BaseModel):
    id: str
    name: str
    city: str
    state: str
    email: str
    created_at: str
    updated_at: str


def new_customer_id() -> str:
    """A short UUID: the first 8 hex characters of a UUID4."""
    return uuid.uuid4().hex[:8]


def row_to_customer(row) -> Customer:
    cid, name, city, state, email, created_at, updated_at = row
    return Customer(id=cid, name=name, city=city, state=state, email=email,
                    created_at=created_at.isoformat(), updated_at=updated_at.isoformat())


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.ensure_schema()
    yield


app = FastAPI(title="registration-service", lifespan=lifespan)
observability.instrument(app)

COLUMNS = "id, name, city, state, email, created_at, updated_at"


@app.get("/actuator/health")
@app.get("/actuator/health/liveness")
def liveness():
    return {"status": "UP"}


@app.get("/actuator/health/readiness")
def readiness(response: Response):
    if db.ping():
        return {"status": "UP", "components": {"db": {"status": "UP"}}}
    response.status_code = 503
    return {"status": "OUT_OF_SERVICE", "components": {"db": {"status": "DOWN"}}}


@app.post("/customers", status_code=201, response_model=Customer)
def register(req: RegistrationRequest):
    cid = new_customer_id()
    with db.pool().connection() as conn:
        row = conn.execute(
            f"INSERT INTO customers (id, name, city, state, email) VALUES (%s, %s, %s, %s, %s) RETURNING {COLUMNS}",
            (cid, req.name.strip(), req.city.strip(), req.state.strip(), req.email.strip()),
        ).fetchone()
    log.info("Registered customer %s (%s, %s %s)", cid, req.name, req.city, req.state)
    return row_to_customer(row)


@app.get("/customers/{customer_id}", response_model=Customer)
def get_customer(customer_id: str):
    with db.pool().connection() as conn:
        row = conn.execute(f"SELECT {COLUMNS} FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return row_to_customer(row)


def run() -> None:
    import uvicorn

    uvicorn.run("registration_service.main:app", host="0.0.0.0", port=config.HTTP_PORT, log_level="info")
