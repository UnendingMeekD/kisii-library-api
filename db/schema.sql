-- Kisii University Library: database schema (SQLite)
-- Run with:  sqlite3 library.db < schema.sql

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS books (
    id              TEXT PRIMARY KEY,
    isbn            TEXT NOT NULL UNIQUE,
    title           TEXT NOT NULL,
    authors         TEXT NOT NULL,              -- list of names, saved as JSON text
    categories      TEXT NOT NULL DEFAULT '[]', -- list of names, saved as JSON text
    publisher       TEXT,
    publishedYear   INTEGER,
    totalCopies     INTEGER NOT NULL CHECK (totalCopies >= 0),
    availableCopies INTEGER NOT NULL CHECK (availableCopies >= 0)
);

CREATE TABLE IF NOT EXISTS members (
    id           TEXT PRIMARY KEY,
    regNo        TEXT NOT NULL UNIQUE,
    fullName     TEXT NOT NULL,
    email        TEXT NOT NULL,
    phone        TEXT,
    memberType   TEXT NOT NULL CHECK (memberType IN ('student', 'staff')),
    status       TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'inactive')),
    registeredAt TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS loans (
    id         TEXT PRIMARY KEY,
    memberId   TEXT NOT NULL REFERENCES members(id),
    bookId     TEXT NOT NULL REFERENCES books(id),
    borrowedAt TEXT NOT NULL,
    dueDate    TEXT NOT NULL,
    returnedAt TEXT,
    renewals   INTEGER NOT NULL DEFAULT 0 CHECK (renewals >= 0),
    status     TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'returned', 'overdue'))
);

CREATE TABLE IF NOT EXISTS reservations (
    id         TEXT PRIMARY KEY,
    memberId   TEXT NOT NULL REFERENCES members(id),
    bookId     TEXT NOT NULL REFERENCES books(id),
    reservedAt TEXT NOT NULL,
    position   INTEGER NOT NULL CHECK (position >= 1),
    status     TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'ready', 'fulfilled', 'cancelled'))
);

CREATE TABLE IF NOT EXISTS fines (
    id        TEXT PRIMARY KEY,
    loanId    TEXT NOT NULL REFERENCES loans(id),
    memberId  TEXT NOT NULL REFERENCES members(id),
    amount    REAL NOT NULL CHECK (amount >= 0),
    currency  TEXT NOT NULL DEFAULT 'KES',
    reason    TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'unpaid' CHECK (status IN ('unpaid', 'paid', 'waived')),
    createdAt TEXT NOT NULL,
    paidAt    TEXT
);

CREATE TABLE IF NOT EXISTS payments (
    id        TEXT PRIMARY KEY,
    fineId    TEXT NOT NULL REFERENCES fines(id),
    method    TEXT NOT NULL CHECK (method IN ('mpesa', 'cash')),
    amount    REAL NOT NULL CHECK (amount > 0),
    reference TEXT,
    paidAt    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT
);

CREATE TABLE IF NOT EXISTS authors (
    id        TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    biography TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id        TEXT PRIMARY KEY,
    memberId  TEXT NOT NULL REFERENCES members(id),
    channel   TEXT NOT NULL CHECK (channel IN ('email', 'sms')),
    subject   TEXT,
    body      TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'sent', 'failed')),
    createdAt TEXT NOT NULL
);

-- indexes for the searches the API does most
CREATE INDEX IF NOT EXISTS idx_loans_member        ON loans(memberId);
CREATE INDEX IF NOT EXISTS idx_loans_book          ON loans(bookId);
CREATE INDEX IF NOT EXISTS idx_reservations_book   ON reservations(bookId, status);
CREATE INDEX IF NOT EXISTS idx_fines_member        ON fines(memberId);
CREATE INDEX IF NOT EXISTS idx_payments_fine       ON payments(fineId);
CREATE INDEX IF NOT EXISTS idx_notifications_member ON notifications(memberId);
