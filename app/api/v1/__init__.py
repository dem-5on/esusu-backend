from fastapi import APIRouter
from app.api.v1.routes import auth, users, groups, invites, disputes, notifications, contributions, payouts, emergency_fund, swaps, platform_config

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(groups.router, prefix="/groups", tags=["groups"])
api_router.include_router(invites.router, prefix="/invites", tags=["invites"])
api_router.include_router(disputes.router, prefix="/groups", tags=["disputes"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["notifications"])
api_router.include_router(contributions.router, tags=["contributions"])
api_router.include_router(payouts.router, tags=["payouts"])
api_router.include_router(emergency_fund.router, tags=["emergency-fund"])
api_router.include_router(swaps.router, tags=["swaps"])
api_router.include_router(platform_config.router, tags=["platform-config"])
