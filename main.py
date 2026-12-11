import datetime
import json
import os
import urllib.request
import uuid
from typing import Optional

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, Response, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import APIKeyHeader, HTTPBearer
from starlette.exceptions import HTTPException as StarletteHTTPException

from database import get_db, make_tables
from models import (
    AuthorInput,
    Book,
    BookInput,
    BorrowRequest,
    CalculateFineRequest,
    CategorizeRequest,
    CategoryInput,
    ChatRequest,
    EmailRequest,
    Member,
    MemberInput,
    MpesaRequest,
    PaymentRequest,
    ReservationRequest,
    SmsRequest,
    TokenRequest,
)


# ---------- login settings ----------

secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me-please-make-it-long-123")
api_key = os.environ.get("API_KEY", "ksu-library-key")
admin_password = os.environ.get("ADMIN_PASSWORD", "admin123")
member_password = "library123"

bearer_scheme = HTTPBearer(auto_error=False)
key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)

# these two work without logging in
public_paths = ["/", "/v1/health", "/v1/auth/token"]


def check_login(request: Request, bearer=Security(bearer_scheme), key=Security(key_scheme)):
    if request.url.path in public_paths:
        return "public"

    if key is None and bearer is None:
        raise HTTPException(status_code=401, detail="please log in first")

    role = None

    if key is not None:
        if key != api_key:
            raise HTTPException(status_code=401, detail="wrong api key")
        role = "admin"

    if bearer is not None:
        try:
            data = jwt.decode(bearer.credentials, secret_key, algorithms=["HS256"])
        except Exception:
            raise HTTPException(status_code=401, detail="token is wrong or expired")
        if role is None:
            role = data["role"]

    return role


def need_admin(role=Depends(check_login)):
    if role != "admin":
        raise HTTPException(status_code=403, detail="admins only")
    return role


app = FastAPI(
    title="Kisii University Library API",
    version="1.0.0",
    dependencies=[Depends(check_login)],
)

make_tables()


# ---------- error format from the spec: code + message ----------

error_codes = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    502: "BAD_GATEWAY",
}


@app.exception_handler(StarletteHTTPException)
def show_http_error(request: Request, error: StarletteHTTPException):
    code = error_codes.get(error.status_code, "ERROR")
    return JSONResponse(status_code=error.status_code, content={"code": code, "message": str(error.detail)})


# the spec says bad input is 400, FastAPI says 422, so we change it here
@app.exception_handler(RequestValidationError)
def show_validation_error(request: Request, error: RequestValidationError):
    details = []
    for item in error.errors():
        place = ".".join(str(part) for part in item["loc"])
        details.append(place + ": " + item["msg"])
    return JSONResponse(status_code=400, content={"code": "BAD_REQUEST", "message": "invalid request", "details": details})

# the main address sends people to the docs page
@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(url="/docs")


@app.get("/v1/health")
def health():
    return {"status": "healthy"}


# turns a database row into the book we send back
def row_to_book(row):
    book = {
        "id": row["id"],
        "isbn": row["isbn"],
        "title": row["title"],
        "authors": json.loads(row["authors"]),
        "categories": json.loads(row["categories"]),
        "publisher": row["publisher"],
        "publishedYear": row["publishedYear"],
        "totalCopies": row["totalCopies"],
        "availableCopies": row["availableCopies"],
    }
    # the spec does not allow null, so leave empty fields out
    if book["publisher"] is None:
        del book["publisher"]
    if book["publishedYear"] is None:
        del book["publishedYear"]
    return book


@app.post("/v1/books", status_code=201, response_model=Book, response_model_exclude_none=True)
def create_book(new_book: BookInput):
    if len(new_book.authors) == 0:
        raise HTTPException(status_code=400, detail="need at least one author")
    if new_book.totalCopies < 0:
        raise HTTPException(status_code=400, detail="totalCopies cannot be negative")

    db = get_db()

    # same isbn twice is a conflict
    old = db.execute("SELECT id FROM books WHERE isbn = ?", (new_book.isbn,)).fetchone()
    if old is not None:
        db.close()
        raise HTTPException(status_code=409, detail="a book with this isbn already exists")

    book_id = str(uuid.uuid4())

    db.execute(
        "INSERT INTO books (id, isbn, title, authors, categories, publisher, publishedYear, totalCopies, availableCopies) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            book_id,
            new_book.isbn,
            new_book.title,
            json.dumps(new_book.authors),
            json.dumps(new_book.categories),
            new_book.publisher,
            new_book.publishedYear,
            new_book.totalCopies,
            new_book.totalCopies,
        ),
    )
    db.commit()

    row = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    db.close()
    return row_to_book(row)


@app.get("/v1/books")
def list_books(q: str = "", category: str = "", available: bool = False, page: int = 1, pageSize: int = 20):
    if page < 1 or pageSize < 1 or pageSize > 100:
        raise HTTPException(status_code=400, detail="bad page or pageSize")

    db = get_db()
    rows = db.execute("SELECT * FROM books").fetchall()
    db.close()

    books = []
    for row in rows:
        book = row_to_book(row)

        if q != "":
            text = book["title"] + " " + book["isbn"] + " " + " ".join(book["authors"])
            if q.lower() not in text.lower():
                continue

        if category != "":
            found = False
            for name in book["categories"]:
                if name.lower() == category.lower():
                    found = True
            if not found:
                continue

        if available and book["availableCopies"] < 1:
            continue

        books.append(book)

    total = len(books)
    start = (page - 1) * pageSize
    end = start + pageSize

    return {
        "data": books[start:end],
        "page": page,
        "pageSize": pageSize,
        "total": total,
    }


@app.get("/v1/books/{bookId}", response_model=Book, response_model_exclude_none=True)
def get_book(bookId: str):
    db = get_db()
    row = db.execute("SELECT * FROM books WHERE id = ?", (bookId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="book not found")

    return row_to_book(row)


@app.put("/v1/books/{bookId}", response_model=Book, response_model_exclude_none=True)
def update_book(bookId: str, new_book: BookInput):
    if len(new_book.authors) == 0:
        raise HTTPException(status_code=400, detail="need at least one author")
    if new_book.totalCopies < 0:
        raise HTTPException(status_code=400, detail="totalCopies cannot be negative")

    db = get_db()

    row = db.execute("SELECT * FROM books WHERE id = ?", (bookId,)).fetchone()
    if row is None:
        db.close()
        raise HTTPException(status_code=404, detail="book not found")

    # the isbn can't belong to a different book
    other = db.execute("SELECT id FROM books WHERE isbn = ? AND id != ?", (new_book.isbn, bookId)).fetchone()
    if other is not None:
        db.close()
        raise HTTPException(status_code=409, detail="another book already has this isbn")

    # copies that are out on loan right now
    count = db.execute("SELECT COUNT(*) FROM loans WHERE bookId = ? AND status != 'returned'", (bookId,)).fetchone()[0]
    if new_book.totalCopies < count:
        db.close()
        raise HTTPException(status_code=409, detail="totalCopies is less than the copies on loan")

    available = new_book.totalCopies - count

    db.execute(
        "UPDATE books SET isbn = ?, title = ?, authors = ?, categories = ?, publisher = ?, publishedYear = ?, totalCopies = ?, availableCopies = ? WHERE id = ?",
        (
            new_book.isbn,
            new_book.title,
            json.dumps(new_book.authors),
            json.dumps(new_book.categories),
            new_book.publisher,
            new_book.publishedYear,
            new_book.totalCopies,
            available,
            bookId,
        ),
    )
    db.commit()

    row = db.execute("SELECT * FROM books WHERE id = ?", (bookId,)).fetchone()
    db.close()
    return row_to_book(row)


@app.delete("/v1/books/{bookId}", status_code=204)
def delete_book(bookId: str):
    db = get_db()

    row = db.execute("SELECT id FROM books WHERE id = ?", (bookId,)).fetchone()
    if row is None:
        db.close()
        raise HTTPException(status_code=404, detail="book not found")

    # can't delete a book that is still out on loan
    count = db.execute("SELECT COUNT(*) FROM loans WHERE bookId = ? AND status != 'returned'", (bookId,)).fetchone()[0]
    if count > 0:
        db.close()
        raise HTTPException(status_code=409, detail="book is on loan, cannot delete")

    db.execute("DELETE FROM books WHERE id = ?", (bookId,))
    db.commit()
    db.close()

    return Response(status_code=204)


# ---------- settings and small helpers ----------

loan_days = 14
max_loans = 5
max_renewals = 2
fine_per_day = 10


def today_date():
    return datetime.datetime.now(datetime.timezone.utc).date()


def now_text():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def check_page(page, pageSize):
    if page < 1 or pageSize < 1 or pageSize > 100:
        raise HTTPException(status_code=400, detail="bad page or pageSize")


def make_page(items, page, pageSize):
    start = (page - 1) * pageSize
    end = start + pageSize
    return {
        "data": items[start:end],
        "page": page,
        "pageSize": pageSize,
        "total": len(items),
    }


def remove_empty(row):
    item = {}
    for name in row.keys():
        if row[name] is not None:
            item[name] = row[name]
    return item


def check_status(status, allowed):
    if status is not None and status not in allowed:
        raise HTTPException(status_code=400, detail="status must be one of: " + ", ".join(allowed))


def check_uuid(text):
    try:
        uuid.UUID(text)
    except ValueError:
        raise HTTPException(status_code=400, detail="id must be a uuid")


# ---------- members ----------

@app.post("/v1/members", status_code=201, response_model=Member, response_model_exclude_none=True)
def register_member(new_member: MemberInput):
    if new_member.memberType not in ["student", "staff"]:
        raise HTTPException(status_code=400, detail="memberType must be student or staff")
    if "@" not in new_member.email:
        raise HTTPException(status_code=400, detail="email does not look right")

    db = get_db()

    old = db.execute("SELECT id FROM members WHERE regNo = ?", (new_member.regNo,)).fetchone()
    if old is not None:
        db.close()
        raise HTTPException(status_code=409, detail="this regNo is already registered")

    member_id = str(uuid.uuid4())

    db.execute(
        "INSERT INTO members (id, regNo, fullName, email, phone, memberType, status, registeredAt) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            member_id,
            new_member.regNo,
            new_member.fullName,
            new_member.email,
            new_member.phone,
            new_member.memberType,
            "active",
            now_text(),
        ),
    )
    db.commit()

    row = db.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
    db.close()
    return remove_empty(row)


@app.get("/v1/members")
def list_members(status: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_status(status, ['active', 'suspended', 'inactive'])
    check_page(page, pageSize)

    db = get_db()
    rows = db.execute("SELECT * FROM members").fetchall()
    db.close()

    members = []
    for row in rows:
        if status is not None and row["status"] != status:
            continue
        members.append(remove_empty(row))

    return make_page(members, page, pageSize)


@app.get("/v1/members/{memberId}", response_model=Member, response_model_exclude_none=True)
def get_member(memberId: str):
    db = get_db()
    row = db.execute("SELECT * FROM members WHERE id = ?", (memberId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="member not found")

    return remove_empty(row)


@app.put("/v1/members/{memberId}", response_model=Member, response_model_exclude_none=True)
def update_member(memberId: str, new_member: MemberInput):
    if new_member.memberType not in ["student", "staff"]:
        raise HTTPException(status_code=400, detail="memberType must be student or staff")
    if "@" not in new_member.email:
        raise HTTPException(status_code=400, detail="email does not look right")

    db = get_db()

    row = db.execute("SELECT * FROM members WHERE id = ?", (memberId,)).fetchone()
    if row is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    other = db.execute("SELECT id FROM members WHERE regNo = ? AND id != ?", (new_member.regNo, memberId)).fetchone()
    if other is not None:
        db.close()
        raise HTTPException(status_code=409, detail="another member has this regNo")

    db.execute(
        "UPDATE members SET regNo = ?, fullName = ?, email = ?, phone = ?, memberType = ? WHERE id = ?",
        (
            new_member.regNo,
            new_member.fullName,
            new_member.email,
            new_member.phone,
            new_member.memberType,
            memberId,
        ),
    )
    db.commit()

    row = db.execute("SELECT * FROM members WHERE id = ?", (memberId,)).fetchone()
    db.close()
    return remove_empty(row)


# delete only makes the member inactive, we keep the record
@app.delete("/v1/members/{memberId}", status_code=204)
def deactivate_member(memberId: str):
    db = get_db()

    row = db.execute("SELECT id FROM members WHERE id = ?", (memberId,)).fetchone()
    if row is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    count = db.execute("SELECT COUNT(*) FROM loans WHERE memberId = ? AND status != 'returned'", (memberId,)).fetchone()[0]
    if count > 0:
        db.close()
        raise HTTPException(status_code=409, detail="member still has books on loan")

    db.execute("UPDATE members SET status = 'inactive' WHERE id = ?", (memberId,))
    db.commit()
    db.close()

    return Response(status_code=204)


# ---------- loans ----------

def row_to_loan(row):
    loan = dict(row)
    # past the due date and not returned means overdue
    if loan["status"] == "active" and loan["dueDate"] < today_date().isoformat():
        loan["status"] = "overdue"
    return loan


@app.post("/v1/loans", status_code=201)
def borrow_book(data: BorrowRequest):
    db = get_db()

    member = db.execute("SELECT * FROM members WHERE id = ?", (data.memberId,)).fetchone()
    if member is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    book = db.execute("SELECT * FROM books WHERE id = ?", (data.bookId,)).fetchone()
    if book is None:
        db.close()
        raise HTTPException(status_code=404, detail="book not found")

    if member["status"] != "active":
        db.close()
        raise HTTPException(status_code=409, detail="member is not active")

    count = db.execute("SELECT COUNT(*) FROM loans WHERE memberId = ? AND status != 'returned'", (data.memberId,)).fetchone()[0]
    if count >= max_loans:
        db.close()
        raise HTTPException(status_code=409, detail="loan limit reached")

    if book["availableCopies"] < 1:
        db.close()
        raise HTTPException(status_code=409, detail="no copies available")

    loan_id = str(uuid.uuid4())
    due = today_date() + datetime.timedelta(days=loan_days)

    db.execute(
        "INSERT INTO loans (id, memberId, bookId, borrowedAt, dueDate, returnedAt, renewals, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (loan_id, data.memberId, data.bookId, now_text(), due.isoformat(), None, 0, "active"),
    )
    db.execute("UPDATE books SET availableCopies = availableCopies - 1 WHERE id = ?", (data.bookId,))
    db.commit()

    row = db.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
    db.close()
    return row_to_loan(row)


@app.get("/v1/loans")
def list_loans(status: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_status(status, ['active', 'returned', 'overdue'])
    check_page(page, pageSize)

    db = get_db()
    rows = db.execute("SELECT * FROM loans").fetchall()
    db.close()

    loans = []
    for row in rows:
        loan = row_to_loan(row)
        if status is not None and loan["status"] != status:
            continue
        loans.append(loan)

    return make_page(loans, page, pageSize)


@app.get("/v1/loans/{loanId}")
def get_loan(loanId: str):
    db = get_db()
    row = db.execute("SELECT * FROM loans WHERE id = ?", (loanId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="loan not found")

    return row_to_loan(row)


@app.post("/v1/loans/{loanId}/return")
def return_book(loanId: str):
    db = get_db()

    loan = db.execute("SELECT * FROM loans WHERE id = ?", (loanId,)).fetchone()
    if loan is None:
        db.close()
        raise HTTPException(status_code=404, detail="loan not found")

    if loan["status"] == "returned":
        db.close()
        raise HTTPException(status_code=409, detail="loan was already returned")

    today = today_date()
    due = datetime.date.fromisoformat(loan["dueDate"])

    db.execute("UPDATE loans SET returnedAt = ?, status = 'returned' WHERE id = ?", (now_text(), loanId))
    db.execute("UPDATE books SET availableCopies = availableCopies + 1 WHERE id = ?", (loan["bookId"],))

    # late books get a fine
    if today > due:
        days_late = (today - due).days
        amount = days_late * fine_per_day
        db.execute(
            "INSERT INTO fines (id, loanId, memberId, amount, currency, reason, status, createdAt, paidAt) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), loanId, loan["memberId"], amount, "KES", "overdue", "unpaid", now_text(), None),
        )

    db.commit()

    row = db.execute("SELECT * FROM loans WHERE id = ?", (loanId,)).fetchone()
    db.close()
    return row_to_loan(row)


@app.post("/v1/loans/{loanId}/renew")
def renew_loan(loanId: str):
    db = get_db()

    loan = db.execute("SELECT * FROM loans WHERE id = ?", (loanId,)).fetchone()
    if loan is None:
        db.close()
        raise HTTPException(status_code=404, detail="loan not found")

    if loan["status"] == "returned":
        db.close()
        raise HTTPException(status_code=409, detail="loan was already returned")

    due = datetime.date.fromisoformat(loan["dueDate"])
    if due < today_date():
        db.close()
        raise HTTPException(status_code=409, detail="loan is overdue, return the book first")

    if loan["renewals"] >= max_renewals:
        db.close()
        raise HTTPException(status_code=409, detail="renewal limit reached")

    waiting = db.execute("SELECT COUNT(*) FROM reservations WHERE bookId = ? AND status = 'waiting'", (loan["bookId"],)).fetchone()[0]
    if waiting > 0:
        db.close()
        raise HTTPException(status_code=409, detail="someone has reserved this book")

    new_due = due + datetime.timedelta(days=loan_days)

    db.execute("UPDATE loans SET dueDate = ?, renewals = renewals + 1 WHERE id = ?", (new_due.isoformat(), loanId))
    db.commit()

    row = db.execute("SELECT * FROM loans WHERE id = ?", (loanId,)).fetchone()
    db.close()
    return row_to_loan(row)


@app.get("/v1/members/{memberId}/loans")
def list_member_loans(memberId: str, status: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_status(status, ['active', 'returned', 'overdue'])
    check_page(page, pageSize)

    db = get_db()

    member = db.execute("SELECT id FROM members WHERE id = ?", (memberId,)).fetchone()
    if member is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    rows = db.execute("SELECT * FROM loans WHERE memberId = ?", (memberId,)).fetchall()
    db.close()

    loans = []
    for row in rows:
        loan = row_to_loan(row)
        if status is not None and loan["status"] != status:
            continue
        loans.append(loan)

    return make_page(loans, page, pageSize)


# ---------- reservations ----------

@app.post("/v1/reservations", status_code=201)
def reserve_book(data: ReservationRequest):
    db = get_db()

    member = db.execute("SELECT id FROM members WHERE id = ?", (data.memberId,)).fetchone()
    if member is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    book = db.execute("SELECT * FROM books WHERE id = ?", (data.bookId,)).fetchone()
    if book is None:
        db.close()
        raise HTTPException(status_code=404, detail="book not found")

    # only reserve when there are no free copies
    if book["availableCopies"] > 0:
        db.close()
        raise HTTPException(status_code=409, detail="this book is available, borrow it instead")

    old = db.execute(
        "SELECT id FROM reservations WHERE memberId = ? AND bookId = ? AND status = 'waiting'",
        (data.memberId, data.bookId),
    ).fetchone()
    if old is not None:
        db.close()
        raise HTTPException(status_code=409, detail="you already reserved this book")

    count = db.execute("SELECT COUNT(*) FROM reservations WHERE bookId = ? AND status = 'waiting'", (data.bookId,)).fetchone()[0]
    position = count + 1

    reservation_id = str(uuid.uuid4())

    db.execute(
        "INSERT INTO reservations (id, memberId, bookId, reservedAt, position, status) VALUES (?, ?, ?, ?, ?, ?)",
        (reservation_id, data.memberId, data.bookId, now_text(), position, "waiting"),
    )
    db.commit()

    row = db.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
    db.close()
    return dict(row)


@app.get("/v1/reservations")
def list_reservations(status: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_status(status, ['waiting', 'ready', 'fulfilled', 'cancelled'])
    check_page(page, pageSize)

    db = get_db()
    rows = db.execute("SELECT * FROM reservations").fetchall()
    db.close()

    reservations = []
    for row in rows:
        if status is not None and row["status"] != status:
            continue
        reservations.append(dict(row))

    return make_page(reservations, page, pageSize)


@app.get("/v1/reservations/{reservationId}")
def get_reservation(reservationId: str):
    db = get_db()
    row = db.execute("SELECT * FROM reservations WHERE id = ?", (reservationId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="reservation not found")

    return dict(row)


@app.delete("/v1/reservations/{reservationId}", status_code=204)
def cancel_reservation(reservationId: str):
    db = get_db()

    row = db.execute("SELECT * FROM reservations WHERE id = ?", (reservationId,)).fetchone()
    if row is None:
        db.close()
        raise HTTPException(status_code=404, detail="reservation not found")

    if row["status"] != "waiting":
        db.close()
        raise HTTPException(status_code=409, detail="only waiting reservations can be cancelled")

    db.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservationId,))

    # everyone behind this one moves up a place
    db.execute(
        "UPDATE reservations SET position = position - 1 WHERE bookId = ? AND status = 'waiting' AND position > ?",
        (row["bookId"], row["position"]),
    )
    db.commit()
    db.close()

    return Response(status_code=204)


# ---------- fines ----------

@app.get("/v1/fines")
def list_fines(status: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_status(status, ['unpaid', 'paid', 'waived'])
    check_page(page, pageSize)

    db = get_db()
    rows = db.execute("SELECT * FROM fines").fetchall()
    db.close()

    fines = []
    for row in rows:
        if status is not None and row["status"] != status:
            continue
        fines.append(dict(row))

    return make_page(fines, page, pageSize)


# only works out the amount, nothing is saved
@app.post("/v1/fines/calculate")
def calculate_fine(data: CalculateFineRequest):
    db = get_db()
    loan = db.execute("SELECT * FROM loans WHERE id = ?", (data.loanId,)).fetchone()
    db.close()

    if loan is None:
        raise HTTPException(status_code=404, detail="loan not found")

    due = datetime.date.fromisoformat(loan["dueDate"])

    if loan["status"] == "returned":
        end = datetime.date.fromisoformat(loan["returnedAt"][:10])
    else:
        end = today_date()

    days_late = (end - due).days
    if days_late < 0:
        days_late = 0

    return {
        "loanId": data.loanId,
        "daysOverdue": days_late,
        "amount": float(days_late * fine_per_day),
        "currency": "KES",
    }


@app.get("/v1/fines/{fineId}")
def get_fine(fineId: str):
    db = get_db()
    row = db.execute("SELECT * FROM fines WHERE id = ?", (fineId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="fine not found")

    return dict(row)


@app.post("/v1/fines/{fineId}/payments", status_code=201)
def pay_fine(fineId: str, data: PaymentRequest):
    if data.method not in ["mpesa", "cash"]:
        raise HTTPException(status_code=400, detail="method must be mpesa or cash")

    db = get_db()

    fine = db.execute("SELECT * FROM fines WHERE id = ?", (fineId,)).fetchone()
    if fine is None:
        db.close()
        raise HTTPException(status_code=404, detail="fine not found")

    if fine["status"] != "unpaid":
        db.close()
        raise HTTPException(status_code=409, detail="this fine is not unpaid")

    if data.amount < fine["amount"]:
        db.close()
        raise HTTPException(status_code=400, detail="amount is less than the fine")

    payment_id = str(uuid.uuid4())
    paid_time = now_text()

    db.execute(
        "INSERT INTO payments (id, fineId, method, amount, reference, paidAt) VALUES (?, ?, ?, ?, ?, ?)",
        (payment_id, fineId, data.method, data.amount, data.reference, paid_time),
    )
    db.execute("UPDATE fines SET status = 'paid', paidAt = ? WHERE id = ?", (paid_time, fineId))
    db.commit()

    row = db.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    db.close()
    return dict(row)


@app.get("/v1/members/{memberId}/fines")
def list_member_fines(memberId: str, status: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_status(status, ['unpaid', 'paid', 'waived'])
    check_page(page, pageSize)

    db = get_db()

    member = db.execute("SELECT id FROM members WHERE id = ?", (memberId,)).fetchone()
    if member is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    rows = db.execute("SELECT * FROM fines WHERE memberId = ?", (memberId,)).fetchall()
    db.close()

    fines = []
    for row in rows:
        if status is not None and row["status"] != status:
            continue
        fines.append(dict(row))

    return make_page(fines, page, pageSize)


# ---------- categories ----------

@app.post("/v1/categories", status_code=201)
def create_category(data: CategoryInput, role=Depends(need_admin)):
    db = get_db()

    old = db.execute("SELECT id FROM categories WHERE LOWER(name) = ?", (data.name.lower(),)).fetchone()
    if old is not None:
        db.close()
        raise HTTPException(status_code=409, detail="category already exists")

    category_id = str(uuid.uuid4())
    db.execute("INSERT INTO categories (id, name, description) VALUES (?, ?, ?)", (category_id, data.name, data.description))
    db.commit()

    row = db.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    db.close()
    return remove_empty(row)


@app.get("/v1/categories")
def list_categories(page: int = 1, pageSize: int = 20):
    check_page(page, pageSize)

    db = get_db()
    rows = db.execute("SELECT * FROM categories").fetchall()
    db.close()

    categories = []
    for row in rows:
        categories.append(remove_empty(row))

    return make_page(categories, page, pageSize)


@app.get("/v1/categories/{categoryId}")
def get_category(categoryId: str):
    db = get_db()
    row = db.execute("SELECT * FROM categories WHERE id = ?", (categoryId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="category not found")

    return remove_empty(row)


# ---------- authors ----------

@app.post("/v1/authors", status_code=201)
def create_author(data: AuthorInput, role=Depends(need_admin)):
    author_id = str(uuid.uuid4())

    db = get_db()
    db.execute("INSERT INTO authors (id, name, biography) VALUES (?, ?, ?)", (author_id, data.name, data.biography))
    db.commit()

    row = db.execute("SELECT * FROM authors WHERE id = ?", (author_id,)).fetchone()
    db.close()
    return remove_empty(row)


@app.get("/v1/authors")
def list_authors(page: int = 1, pageSize: int = 20):
    check_page(page, pageSize)

    db = get_db()
    rows = db.execute("SELECT * FROM authors").fetchall()
    db.close()

    authors = []
    for row in rows:
        authors.append(remove_empty(row))

    return make_page(authors, page, pageSize)


@app.get("/v1/authors/{authorId}")
def get_author(authorId: str):
    db = get_db()
    row = db.execute("SELECT * FROM authors WHERE id = ?", (authorId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="author not found")

    return remove_empty(row)


# ---------- notifications ----------
# we do not really send anything, we just save it and mark it sent

def save_notification(member_id, channel, subject, body):
    db = get_db()

    member = db.execute("SELECT id FROM members WHERE id = ?", (member_id,)).fetchone()
    if member is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    notification_id = str(uuid.uuid4())
    db.execute(
        "INSERT INTO notifications (id, memberId, channel, subject, body, status, createdAt) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (notification_id, member_id, channel, subject, body, "sent", now_text()),
    )
    db.commit()

    row = db.execute("SELECT * FROM notifications WHERE id = ?", (notification_id,)).fetchone()
    db.close()
    return dict(row)


@app.post("/v1/notifications/email", status_code=201)
def send_email(data: EmailRequest):
    return save_notification(data.memberId, "email", data.subject, data.body)


@app.post("/v1/notifications/sms", status_code=201)
def send_sms(data: SmsRequest):
    if len(data.message) > 160:
        raise HTTPException(status_code=400, detail="sms can only be 160 characters")
    return save_notification(data.memberId, "sms", None, data.message)


@app.get("/v1/notifications")
def list_notifications(memberId: Optional[str] = None, page: int = 1, pageSize: int = 20):
    check_page(page, pageSize)
    if memberId is not None:
        check_uuid(memberId)

    db = get_db()
    rows = db.execute("SELECT * FROM notifications").fetchall()
    db.close()

    notifications = []
    for row in rows:
        if memberId is not None and row["memberId"] != memberId:
            continue
        notifications.append(remove_empty(row))

    return make_page(notifications, page, pageSize)


@app.get("/v1/notifications/{notificationId}")
def get_notification(notificationId: str):
    db = get_db()
    row = db.execute("SELECT * FROM notifications WHERE id = ?", (notificationId,)).fetchone()
    db.close()

    if row is None:
        raise HTTPException(status_code=404, detail="notification not found")

    return dict(row)


# ---------- login ----------

@app.post("/v1/auth/token")
def get_token(data: TokenRequest):
    role = None

    if data.username == "admin" and data.password == admin_password:
        role = "admin"
    else:
        # members log in with their regNo
        db = get_db()
        member = db.execute("SELECT status FROM members WHERE regNo = ?", (data.username,)).fetchone()
        db.close()
        if member is not None and member["status"] == "active" and data.password == member_password:
            role = "member"

    if role is None:
        raise HTTPException(status_code=401, detail="wrong username or password")

    seconds = 3600
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    token = jwt.encode({"sub": data.username, "role": role, "exp": expires}, secret_key, algorithm="HS256")

    return {"accessToken": token, "tokenType": "Bearer", "expiresIn": seconds}


# ---------- external services ----------

# the real student system is not available, so we check our own members table
@app.get("/v1/external/students/{regNo}/verify")
def verify_student(regNo: str):
    db = get_db()
    member = db.execute("SELECT * FROM members WHERE regNo = ?", (regNo,)).fetchone()
    db.close()

    if member is None:
        raise HTTPException(status_code=404, detail="student not found")

    return {
        "regNo": regNo,
        "enrolled": member["status"] == "active",
        "fullName": member["fullName"],
    }


# asks the Open Library website about a book
def ask_open_library(isbn):
    url = "https://openlibrary.org/api/books?bibkeys=ISBN:" + isbn + "&format=json&jscmd=data"
    try:
        answer = urllib.request.urlopen(url, timeout=5)
        return json.loads(answer.read())
    except Exception:
        raise HTTPException(status_code=502, detail="could not reach Open Library")

@app.get("/v1/external/isbn/{isbn}")
def lookup_isbn(isbn: str):
    # a real isbn is 10 or 13 characters, digits (the last one can be X)
    clean = isbn.replace("-", "")
    if len(clean) not in [10, 13] or not clean[:-1].isdigit() or not (clean[-1].isdigit() or clean[-1] in "xX"):
        raise HTTPException(status_code=404, detail="no book found for this isbn")

    result = ask_open_library(clean)

    item = result.get("ISBN:" + clean)
    if item is None:
        raise HTTPException(status_code=404, detail="no book found for this isbn")

    authors = []
    for person in item.get("authors", []):
        if "name" in person:
            authors.append(person["name"])

    book = {"isbn": isbn, "title": item.get("title", "Unknown title"), "authors": authors}

    publishers = item.get("publishers", [])
    if len(publishers) > 0 and "name" in publishers[0]:
        book["publisher"] = publishers[0]["name"]

    date_text = item.get("publish_date", "")
    if len(date_text) >= 4 and date_text[-4:].isdigit():
        book["publishedYear"] = int(date_text[-4:])

    return book

# pretend M-Pesa: the real one needs Safaricom Daraja keys
@app.post("/v1/payments/mpesa/initiate", status_code=202)
def start_mpesa(data: MpesaRequest):
    phone = data.phoneNumber
    if not phone.isdigit() or len(phone) != 12 or not phone.startswith("254"):
        raise HTTPException(status_code=400, detail="phone must look like 254700000000")

    db = get_db()
    fine = db.execute("SELECT * FROM fines WHERE id = ?", (data.fineId,)).fetchone()
    db.close()

    if fine is None:
        raise HTTPException(status_code=404, detail="fine not found")
    if fine["status"] != "unpaid":
        raise HTTPException(status_code=409, detail="this fine is not unpaid")

    return {"checkoutRequestId": "ws_CO_" + str(uuid.uuid4()), "status": "pending"}


# ---------- "smart" features ----------
# these use simple rules and counting, no outside AI service

stop_words = ["a", "an", "the", "for", "on", "of", "to", "and", "in", "me", "some", "books", "book", "about", "i", "want", "need", "beginner", "good"]

category_words = {
    "Software Engineering": ["software", "code", "programming", "python", "java", "agile", "design", "api"],
    "Databases": ["database", "sql", "data", "query", "table", "sqlite", "mysql"],
    "Networking": ["network", "internet", "protocol", "tcp", "wireless", "routing"],
    "Mathematics": ["math", "algebra", "calculus", "statistics", "geometry", "numbers"],
    "Artificial Intelligence": ["ai", "machine", "learning", "neural", "intelligence", "robot"],
    "Business": ["business", "management", "marketing", "finance", "economics", "accounting"],
    "Fiction": ["novel", "story", "fiction", "tales", "adventure"],
}


def split_words(text):
    words = []
    for word in text.lower().replace(",", " ").replace(".", " ").replace("?", " ").split():
        if word not in stop_words:
            words.append(word)
    return words


@app.get("/v1/ai/recommendations/{memberId}")
def recommend_books(memberId: str, limit: int = 5):
    if limit < 1 or limit > 20:
        raise HTTPException(status_code=400, detail="limit must be 1 to 20")

    db = get_db()

    member = db.execute("SELECT id FROM members WHERE id = ?", (memberId,)).fetchone()
    if member is None:
        db.close()
        raise HTTPException(status_code=404, detail="member not found")

    borrowed = db.execute(
        "SELECT books.* FROM loans JOIN books ON loans.bookId = books.id WHERE loans.memberId = ?",
        (memberId,),
    ).fetchall()
    all_books = db.execute("SELECT * FROM books WHERE availableCopies > 0").fetchall()
    all_loans = db.execute("SELECT bookId FROM loans").fetchall()
    db.close()

    borrowed_ids = []
    for row in borrowed:
        borrowed_ids.append(row["id"])

    results = []

    # first try books from the same categories
    for book in all_books:
        if book["id"] in borrowed_ids:
            continue
        book_categories = json.loads(book["categories"])
        for old_book in borrowed:
            old_categories = json.loads(old_book["categories"])
            same = False
            for name in book_categories:
                if name in old_categories:
                    same = True
            if same:
                results.append({"book": row_to_book(book), "reason": "Because you borrowed " + old_book["title"]})
                break

    # if that is not enough, add the most borrowed books
    if len(results) < limit:
        counts = {}
        for loan in all_loans:
            counts[loan["bookId"]] = counts.get(loan["bookId"], 0) + 1

        popular = sorted(all_books, key=lambda b: counts.get(b["id"], 0), reverse=True)
        for book in popular:
            if book["id"] in borrowed_ids:
                continue
            already = False
            for item in results:
                if item["book"]["id"] == book["id"]:
                    already = True
            if not already:
                results.append({"book": row_to_book(book), "reason": "Popular with other members"})

    return results[:limit]


@app.get("/v1/ai/search")
def smart_search(q: str):
    words = split_words(q)
    if len(words) == 0:
        return []

    db = get_db()
    rows = db.execute("SELECT * FROM books").fetchall()
    db.close()

    scored = []
    for row in rows:
        book = row_to_book(row)
        score = 0
        title = book["title"].lower()
        authors = " ".join(book["authors"]).lower()
        categories = " ".join(book["categories"]).lower()
        for word in words:
            if word in title:
                score = score + 3
            if word in authors:
                score = score + 2
            if word in categories:
                score = score + 2
        if score > 0:
            scored.append((score, book))

    scored.sort(key=lambda pair: pair[0], reverse=True)

    results = []
    for pair in scored:
        results.append(pair[1])
    return results


@app.get("/v1/ai/forecast/demand")
def forecast_demand(days: int = 30, role=Depends(need_admin)):
    if days < 1 or days > 90:
        raise HTTPException(status_code=400, detail="days must be 1 to 90")

    # count loans from the last 30 days, then scale up or down to the days asked
    since = (today_date() - datetime.timedelta(days=30)).isoformat()

    db = get_db()
    books = db.execute("SELECT id, title FROM books").fetchall()
    loans = db.execute("SELECT bookId FROM loans WHERE borrowedAt >= ?", (since,)).fetchall()
    db.close()

    counts = {}
    for loan in loans:
        counts[loan["bookId"]] = counts.get(loan["bookId"], 0) + 1

    items = []
    for book in books:
        recent = counts.get(book["id"], 0)
        predicted = round(recent * days / 30)
        items.append({"bookId": book["id"], "title": book["title"], "predictedLoans": predicted})

    items.sort(key=lambda item: item["predictedLoans"], reverse=True)

    return {"generatedAt": now_text(), "items": items}


@app.post("/v1/ai/categorize")
def suggest_categories(data: CategorizeRequest):
    text = data.title
    if data.description is not None:
        text = text + " " + data.description
    words = split_words(text)

    suggestions = []
    for name in category_words:
        hits = 0
        for word in words:
            if word in category_words[name]:
                hits = hits + 1
        if hits > 0:
            confidence = hits / 3
            if confidence > 1:
                confidence = 1.0
            suggestions.append({"category": name, "confidence": round(confidence, 2)})

    suggestions.sort(key=lambda item: item["confidence"], reverse=True)
    return {"suggestions": suggestions}


@app.post("/v1/ai/chat")
def chat(data: ChatRequest):
    if data.memberId is not None:
        check_uuid(data.memberId)
    text = data.message.lower()
    reply = "Sorry, I can only help with borrowing, renewing, reserving and fines."

    if "borrow" in text or "limit" in text:
        reply = "You can borrow up to " + str(max_loans) + " books at a time for " + str(loan_days) + " days."
    elif "renew" in text:
        reply = "You can renew a loan " + str(max_renewals) + " times, unless someone has reserved the book or it is overdue."
    elif "reserve" in text:
        reply = "You can reserve a book when all its copies are out. You will be placed in a queue."
    elif "fine" in text or "late" in text:
        reply = "Late books cost " + str(fine_per_day) + " KES per day."
        if data.memberId is not None:
            db = get_db()
            row = db.execute("SELECT COUNT(*), SUM(amount) FROM fines WHERE memberId = ? AND status = 'unpaid'", (data.memberId,)).fetchone()
            db.close()
            if row[0] > 0:
                reply = reply + " You have " + str(row[0]) + " unpaid fine(s) totalling " + str(row[1]) + " KES."
            else:
                reply = reply + " You have no unpaid fines."

    return {"reply": reply}


    # numbers too big or odd characters would crash the database, so we answer 400 instead
@app.exception_handler(OverflowError)
def show_big_number_error(request: Request, error: OverflowError):
    return JSONResponse(status_code=400, content={"code": "BAD_REQUEST", "message": "a number is too big"})


@app.exception_handler(UnicodeEncodeError)
def show_bad_text_error(request: Request, error: UnicodeEncodeError):
    return JSONResponse(status_code=400, content={"code": "BAD_REQUEST", "message": "text has characters we cannot save"})