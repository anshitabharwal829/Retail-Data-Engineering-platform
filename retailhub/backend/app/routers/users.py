from fastapi import APIRouter, Depends

from app.dependencies import get_current_user, require_roles
from app.models import User, UserRole
from app.schemas.auth import Message, UserOut

router = APIRouter(prefix="/api/v1", tags=["users"])


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


@router.get("/admin/ping", response_model=Message)
async def admin_ping(_: User = Depends(require_roles(UserRole.ADMIN))):
    return Message(message="admin access confirmed")


@router.get("/seller/ping", response_model=Message)
async def seller_ping(_: User = Depends(require_roles(UserRole.SELLER, UserRole.ADMIN))):
    return Message(message="seller access confirmed")
