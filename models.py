from typing import List, Optional

from pydantic import BaseModel


class BookInput(BaseModel):
    isbn: str
    title: str
    authors: List[str]
    categories: List[str] = []
    publisher: Optional[str] = None
    publishedYear: Optional[int] = None
    totalCopies: int


class Book(BookInput):
    id: str
    availableCopies: int


class MemberInput(BaseModel):
    regNo: str
    fullName: str
    email: str
    phone: Optional[str] = None
    memberType: str


class Member(MemberInput):
    id: str
    status: str
    registeredAt: str


class BorrowRequest(BaseModel):
    memberId: str
    bookId: str


class ReservationRequest(BaseModel):
    memberId: str
    bookId: str


class CalculateFineRequest(BaseModel):
    loanId: str


class PaymentRequest(BaseModel):
    method: str
    amount: float
    reference: Optional[str] = None


class CategoryInput(BaseModel):
    name: str
    description: Optional[str] = None


class AuthorInput(BaseModel):
    name: str
    biography: Optional[str] = None


class EmailRequest(BaseModel):
    memberId: str
    subject: str
    body: str


class SmsRequest(BaseModel):
    memberId: str
    message: str


class TokenRequest(BaseModel):
    username: str
    password: str


class CategorizeRequest(BaseModel):
    title: str
    description: Optional[str] = None


class ChatRequest(BaseModel):
    memberId: Optional[str] = None
    message: str


class MpesaRequest(BaseModel):
    fineId: str
    phoneNumber: str