# Kisii University Library API

A REST API for the Kisii University Library, built with FastAPI and described in OpenAPI 3.0.3 (openapi.yaml).

## Run it
pip install -r requirements.txt
uvicorn main:app --reload

Then open http://127.0.0.1:8000/docs

## Login (local testing only)
POST /v1/auth/token with username admin and password admin123, then use the token in Authorize.

## What it covers
Books, Members, Loans, Reservations, Fines, Categories, Authors, Notifications, login, ISBN lookup and smart search.