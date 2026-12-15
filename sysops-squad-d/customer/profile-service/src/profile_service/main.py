"""profile-service: list and update customer profiles (stage 1 of the ticket lifecycle)."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from . import config, db, observability

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("profile-service")

observability.setup_tracing(config.SERVICE_NAME)

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class ProfileUpdate(BaseModel):
    """Every field is optional; only the fields present are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = Field(default=None, min_length=1, max_length=80)
    state: str | None = Field(default=None, min_length=1, max_length=40)
    email: str | None = Field(default=None, pattern=EMAIL_PATTERN, max_length=200)


class Customer(BaseModel):
    id: str
    name: str
    city: str
    state: str
    email: str
    created_at: str
    updated_at: str


COLUMNS = "id, name, city, state, email, created_at, updated_at"


def row_to_customer(row) -> Customer:
    cid, name, city, state, email, created_at, updated_at = row
    return Customer(id=cid, name=name, city=city, state=state, email=email,
                    created_at=created_at.isoformat(), updated_at=updated_at.isoformat())


def build_update(update: ProfileUpdate) -> tuple[str, list]:
    """Turn the present fields into a SET clause and its parameters."""
    fields = {k: v.strip() for k, v in update.model_dump(exclude_none=True).items()}
    if not fields:
        raise HTTPException(status_code=400, detail="no fields to update")
    set_clause = ", ".join(f"{column} = %s" for column in fields) + ", updated_at = now()"
    return set_clause, list(fields.values())


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.ensure_schema()
    yield


app = FastAPI(title="profile-service", lifespan=lifespan)
observability.instrument(app)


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


@app.get("/customers", response_model=list[Customer])
def list_customers():
    with db.pool().connection() as conn:
        rows = conn.execute(f"SELECT {COLUMNS} FROM customers ORDER BY created_at DESC").fetchall()
    return [row_to_customer(r) for r in rows]


@app.get("/customers/{customer_id}", response_model=Customer)
def get_customer(customer_id: str):
    with db.pool().connection() as conn:
        row = conn.execute(f"SELECT {COLUMNS} FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return row_to_customer(row)


@app.put("/customers/{customer_id}", response_model=Customer)
def update_customer(customer_id: str, update: ProfileUpdate):
    set_clause, params = build_update(update)
    with db.pool().connection() as conn:
        row = conn.execute(
            f"UPDATE customers SET {set_clause} WHERE id = %s RETURNING {COLUMNS}", [*params, customer_id]
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="customer not found")
    log.info("Updated profile of customer %s: %s", customer_id, sorted(update.model_dump(exclude_none=True)))
    return row_to_customer(row)
