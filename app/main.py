"""
Application factory.

Creates the FastAPI instance and mounts all routers.
Uvicorn entry-point:  uvicorn app.main:app
"""

from fastapi import FastAPI

from app.routers import auth, session

app = FastAPI(title="Game Session Manager", version="1.0.0")

app.include_router(auth.router)
app.include_router(session.router)
