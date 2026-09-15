"""Identity endpoint: who am I, and which roles do I hold (flow F01)."""
from fastapi import APIRouter, Depends

from .. import config
from ..identity import User, current_user

router = APIRouter(tags=["me"])


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {
        "user_id": user.user_id,
        "email": user.email,
        "display_name": user.display_name,
        "roles": sorted(user.roles),
        "is_owner": user.is_owner,
        "version": config.version(),
        "environment": config.env(),
    }
