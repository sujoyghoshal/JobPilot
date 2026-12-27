from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..security import check_credentials, create_access_token, require_admin

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(body: LoginIn):
    if not check_credentials(body.username, body.password):
        raise HTTPException(401, "Invalid username or password")
    return {"access_token": create_access_token(body.username), "token_type": "bearer"}


@router.get("/me")
def me(user: str = Depends(require_admin)):
    return {"username": user}
