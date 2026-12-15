# profile-service

Customer domain (Python, FastAPI). Lists and updates customer profiles in `customer-db`. See the repository
README for the whole system.

Local development:

    uv sync --extra test
    uv run pytest
    DB_URL=postgresql://localhost:5432/customer uv run uvicorn profile_service.main:app --port 8080
