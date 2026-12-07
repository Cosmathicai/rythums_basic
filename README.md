# Simple FastAPI + PostgreSQL API

A minimal Python project that connects to PostgreSQL and exposes a REST API using FastAPI and SQLAlchemy.

## Project Structure

```
.
├── main.py           # FastAPI application and routes
├── database.py       # SQLAlchemy engine, session, and base
├── models.py         # SQLAlchemy ORM models
├── schemas.py        # Pydantic request/response models
├── crud.py           # Database CRUD operations
├── requirements.txt  # Python dependencies
├── .env.example      # Example environment variables
└── README.md
```

## Setup

1. Create a PostgreSQL database and update `.env`:

```bash
cp .env.example .env
# Edit DATABASE_URL in .env
```

2. Create a virtual environment and install dependencies:

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

3. Run the application:

```bash
uvicorn main:app --reload
```

4. Open the interactive docs at:

```
http://127.0.0.1:8000/docs
```

## API Endpoints

| Method | Endpoint        | Description          |
|--------|-----------------|----------------------|
| GET    | `/`             | Root message         |
| GET    | `/health`       | Database health check|
| POST   | `/items`        | Create an item       |
| GET    | `/items`        | List items           |
| GET    | `/items/{id}`   | Get item by id       |
| PUT    | `/items/{id}`   | Update item          |
| DELETE | `/items/{id}`   | Delete item          |

## Example Request

```bash
curl -X POST "http://127.0.0.1:8000/items" \
  -H "Content-Type: application/json" \
  -d '{"name": "Coffee", "description": "Hot black coffee", "price": 5}'
```

pip install upstox-python-sdk python-dotenv websocket-client
