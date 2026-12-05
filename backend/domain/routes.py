"""Assemble notice editing, chapter planning, custody and rehearsal APIs."""
from fastapi import APIRouter

from domain import chain_routes, custody_routes, dispatch_routes, notice_routes, shift_routes

router = APIRouter()
for section in (notice_routes, chain_routes, custody_routes, shift_routes, dispatch_routes):
    router.include_router(section.router)
