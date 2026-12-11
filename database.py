import sqlite3


def get_db():
    db = sqlite3.connect("library.db")
    db.row_factory = sqlite3.Row
    return db


def make_tables():
    db = get_db()

    db.execute("""
        CREATE TABLE IF NOT EXISTS books (
            id TEXT PRIMARY KEY,
            isbn TEXT,
            title TEXT,
            authors TEXT,
            categories TEXT,
            publisher TEXT,
            publishedYear INTEGER,
            totalCopies INTEGER,
            availableCopies INTEGER
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS members (
            id TEXT PRIMARY KEY,
            regNo TEXT,
            fullName TEXT,
            email TEXT,
            phone TEXT,
            memberType TEXT,
            status TEXT,
            registeredAt TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS loans (
            id TEXT PRIMARY KEY,
            memberId TEXT,
            bookId TEXT,
            borrowedAt TEXT,
            dueDate TEXT,
            returnedAt TEXT,
            renewals INTEGER,
            status TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS reservations (
            id TEXT PRIMARY KEY,
            memberId TEXT,
            bookId TEXT,
            reservedAt TEXT,
            position INTEGER,
            status TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS fines (
            id TEXT PRIMARY KEY,
            loanId TEXT,
            memberId TEXT,
            amount REAL,
            currency TEXT,
            reason TEXT,
            status TEXT,
            createdAt TEXT,
            paidAt TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id TEXT PRIMARY KEY,
            fineId TEXT,
            method TEXT,
            amount REAL,
            reference TEXT,
            paidAt TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id TEXT PRIMARY KEY,
            name TEXT,
            description TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS authors (
            id TEXT PRIMARY KEY,
            name TEXT,
            biography TEXT
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id TEXT PRIMARY KEY,
            memberId TEXT,
            channel TEXT,
            subject TEXT,
            body TEXT,
            status TEXT,
            createdAt TEXT
        )
    """)

    db.commit()
    db.close()