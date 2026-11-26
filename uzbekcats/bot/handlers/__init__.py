from aiogram import Router

from . import admin, ads, fallback, groups, menu, start, topup


def build_router() -> Router:
    root = Router(name="root")
    # Tartib muhim: aniq handler'lar avval, fallback eng oxirida
    root.include_routers(groups.router, start.router, admin.router, menu.router, ads.router, topup.router,
                         fallback.router)
    return root
