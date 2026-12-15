# registration-service

Customer domain (Python, FastAPI). Registers customers into `customer-db`. See the repository
README for the whole system.

Local development:

    uv sync --extra test
    uv run pytest
    DB_URL=postgresql://localhost:5432/customer uv run uvicorn registration_service.main:app --port 8080
