from fastapi import APIRouter

from app.api.v1.endpoints import auth, chat, ingest, personas

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(personas.router)
api_router.include_router(ingest.router)
api_router.include_router(chat.router)
