# IRCTC Backend Microservices

Production-grade IRCTC-inspired railway booking backend microservices architecture built with Python and FastAPI.

## Microservices Architecture

- **User Service (user-service)**: User registration, login, JWT authentication, refresh token management, user profiles, session management.
- **Search Service (search-service): Train search, station information, train routes, schedules, seat availability.
- **Booking Service (ooking-service): Ticket booking, seat reservation, temporary seat locking, booking confirmation, PNR generation, cancellation.
- **Payment Service (payment-service): Razorpay integration, payment order creation, payment verification, webhooks, refund management.

## Shared & Infrastructure

- **shared/**: Reusable schemas, custom exceptions, constants, and utility helpers across services.
- **infrastructure/**: Setup documentation and configs for PostgreSQL, Redis, and Message Queue (Celery).

## Technology Stack

- Python 3.12+
- FastAPI
- PostgreSQL
- SQLAlchemy 2.0 Async
- Redis
- Celery
- Pydantic
- JWT Authentication
- HTTPX
- Razorpay
- SendGrid
- Docker
- Pytest
