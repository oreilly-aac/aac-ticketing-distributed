# ticket-creation-service

Customer domain (Python, FastAPI). Creates tickets in `customer-db` and publishes `ticket.created` to the broker. See the repository
README for the whole system.

Local development:

    uv sync --extra test
    uv run pytest
    DB_URL=postgresql://localhost:5432/customer uv run uvicorn ticket_creation_service.main:app --port 8080
