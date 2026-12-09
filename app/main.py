import sqlite3
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import get_db, init_db
from app.schemas import EventCreate, RegistrationCreate


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Event Registration API", lifespan=lifespan)


class APIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message


# All errors go out in the same shape: {"error": "..."}
@app.exception_handler(APIError)
async def api_error_handler(request: Request, exc: APIError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.message})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    if first["type"] == "json_invalid":
        return JSONResponse(status_code=422, content={"error": "Request body is not valid JSON"})

    field = ".".join(str(part) for part in first["loc"] if part not in ("body", "path"))
    return JSONResponse(
        status_code=422,
        content={"error": f"Invalid field '{field}': {first['msg']}"},
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})


def count_registrations(db: sqlite3.Connection, event_id: int) -> int:
    row = db.execute(
        "SELECT COUNT(*) AS total FROM registrations WHERE event_id = ?",
        (event_id,),
    ).fetchone()
    return row["total"]


@app.post("/events", status_code=201)
def create_event(event: EventCreate, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.execute(
        "INSERT INTO events (name, date, capacity) VALUES (?, ?, ?)",
        (event.name, event.date.isoformat(), event.capacity),
    )
    return {
        "id": cursor.lastrowid,
        "name": event.name,
        "date": event.date.isoformat(),
        "capacity": event.capacity,
    }


@app.post("/events/{event_id}/registrations", status_code=201)
def register_for_event(
    event_id: int,
    registration: RegistrationCreate,
    db: sqlite3.Connection = Depends(get_db),
):
    # Take the write lock before counting. Otherwise two requests could both
    # see "1 spot left" and both get in.
    try:
        db.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        raise APIError(503, "Server is busy, please try again")

    try:
        event = db.execute(
            "SELECT id, capacity FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        if event is None:
            raise APIError(404, f"Event with id {event_id} not found")

        already_registered = db.execute(
            "SELECT 1 FROM registrations WHERE event_id = ? AND email = ?",
            (event_id, registration.email),
        ).fetchone()
        if already_registered:
            raise APIError(409, "This email is already registered for this event")

        if count_registrations(db, event_id) >= event["capacity"]:
            raise APIError(409, "Event is full, no spots left")

        try:
            cursor = db.execute(
                "INSERT INTO registrations (event_id, name, email) VALUES (?, ?, ?)",
                (event_id, registration.name, registration.email),
            )
        except sqlite3.IntegrityError:
            # shouldn't happen after the check above, but the UNIQUE constraint is the real guard
            raise APIError(409, "This email is already registered for this event")

        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    return {
        "id": cursor.lastrowid,
        "event_id": event_id,
        "name": registration.name,
        "email": registration.email,
    }


@app.get("/events/{event_id}")
def get_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    event = db.execute(
        "SELECT id, name, date, capacity FROM events WHERE id = ?", (event_id,)
    ).fetchone()
    if event is None:
        raise APIError(404, f"Event with id {event_id} not found")

    registered = count_registrations(db, event_id)
    return {
        "id": event["id"],
        "name": event["name"],
        "date": event["date"],
        "capacity": event["capacity"],
        "registered_count": registered,
        "available_spots": event["capacity"] - registered,
    }
