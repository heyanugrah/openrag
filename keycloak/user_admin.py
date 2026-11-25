import logging
import os
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from keycloak.auth import REALM, require_openrag_admin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/users", tags=["User administration"])

KEYCLOAK_URL = os.getenv("KEYCLOAK_URL", "http://localhost:8080").rstrip("/")
ADMIN_CLIENT_ID = os.getenv("KEYCLOAK_ADMIN_CLIENT_ID", "")
ADMIN_CLIENT_SECRET = os.getenv("KEYCLOAK_ADMIN_CLIENT_SECRET", "")
ADMIN_ROLE = "openrag-admin"
ADMIN_API_BASE = f"{KEYCLOAK_URL}/admin/realms/{quote(REALM, safe='')}"


class ManagedUser(BaseModel):
    id: str
    username: str
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    enabled: bool


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    temporary_password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Username cannot be blank.")
        return normalized


class UpdateUserRequest(BaseModel):
    email: str | None = Field(default=None, max_length=255)
    first_name: str | None = Field(default=None, max_length=255)
    last_name: str | None = Field(default=None, max_length=255)
    enabled: bool | None = None


class ResetPasswordRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    temporary: bool = True


def _read_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        logger.error("Keycloak Admin API returned invalid JSON.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Keycloak returned an invalid response.",
        ) from exc


async def _admin_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
) -> httpx.Response:
    if not ADMIN_CLIENT_ID or not ADMIN_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Keycloak user management is not configured.",
        )

    token_url = f"{KEYCLOAK_URL}/realms/{quote(REALM, safe='')}/protocol/openid-connect/token"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token_response = await client.post(
                token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": ADMIN_CLIENT_ID,
                    "client_secret": ADMIN_CLIENT_SECRET,
                },
            )
            if token_response.status_code != status.HTTP_200_OK:
                logger.error(
                    "Keycloak service-account token request failed with status %s.",
                    token_response.status_code,
                )
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Keycloak service-account authentication failed.",
                )

            token_data = _read_json(token_response)
            if not isinstance(token_data, dict):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Keycloak returned an invalid service token response.",
                )
            access_token = token_data.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Keycloak returned no service access token.",
                )

            response = await client.request(
                method,
                f"{ADMIN_API_BASE}/{path.lstrip('/')}",
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
                json=payload,
            )
    except httpx.RequestError as exc:
        logger.exception("Could not reach the Keycloak Admin API.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Keycloak user management.",
        ) from exc

    if response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(status_code=404, detail="User not found.")
    if response.status_code == status.HTTP_409_CONFLICT:
        raise HTTPException(
            status_code=409,
            detail="A user with that username already exists.",
        )
    if response.is_error:
        logger.error(
            "Keycloak Admin API request %s %s failed with status %s.",
            method,
            path,
            response.status_code,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Keycloak user management failed. Check the service-account permissions.",
        )
    return response


def _managed_user(user: dict[str, Any]) -> ManagedUser:
    user_id = user.get("id")
    username = user.get("username")
    enabled = user.get("enabled")
    if not isinstance(user_id, str) or not isinstance(username, str) or not isinstance(enabled, bool):
        raise HTTPException(status_code=502, detail="Keycloak returned an invalid user.")

    return ManagedUser(
        id=user_id,
        username=username,
        email=user.get("email") if isinstance(user.get("email"), str) else None,
        first_name=user.get("firstName") if isinstance(user.get("firstName"), str) else None,
        last_name=user.get("lastName") if isinstance(user.get("lastName"), str) else None,
        enabled=enabled,
    )


async def _get_user(user_id: str) -> dict[str, Any]:
    response = await _admin_request(
        "GET",
        f"users/{quote(user_id, safe='')}",
    )
    user = _read_json(response)
    if not isinstance(user, dict):
        raise HTTPException(status_code=502, detail="Keycloak returned an invalid user.")
    return user


async def _ensure_admin_remains(user_id: str) -> None:
    response = await _admin_request(
        "GET",
        f"roles/{quote(ADMIN_ROLE, safe='')}/users",
        params={"first": 0, "max": 1000},
    )
    users = _read_json(response)
    if not isinstance(users, list) or not all(isinstance(user, dict) for user in users):
        raise HTTPException(status_code=502, detail="Keycloak returned an invalid role mapping.")

    target_is_admin = any(user.get("id") == user_id for user in users)
    other_enabled_admin_exists = any(
        user.get("id") != user_id and user.get("enabled") for user in users
    )
    if target_is_admin and not other_enabled_admin_exists:
        raise HTTPException(
            status_code=409,
            detail="The last enabled OpenRAG administrator cannot be disabled or deleted.",
        )


@router.get("", response_model=list[ManagedUser])
async def list_users(
    search: str | None = Query(default=None, max_length=120),
    first: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    _: dict = Depends(require_openrag_admin),
):
    params: dict[str, Any] = {"first": first, "max": limit}
    if search and search.strip():
        params["search"] = search.strip()

    response = await _admin_request("GET", "users", params=params)
    users = _read_json(response)
    if not isinstance(users, list) or not all(isinstance(user, dict) for user in users):
        raise HTTPException(status_code=502, detail="Keycloak returned an invalid user list.")
    return [_managed_user(user) for user in users]


@router.post("", response_model=ManagedUser, status_code=status.HTTP_201_CREATED)
async def create_user(
    new_user: CreateUserRequest,
    _: dict = Depends(require_openrag_admin),
):
    payload = {
        "username": new_user.username,
        "email": new_user.email,
        "firstName": new_user.first_name,
        "lastName": new_user.last_name,
        "enabled": True,
        "requiredActions": ["UPDATE_PASSWORD"],
        "credentials": [
            {
                "type": "password",
                "value": new_user.temporary_password,
                "temporary": True,
            }
        ],
    }
    response = await _admin_request("POST", "users", payload=payload)
    location = response.headers.get("Location", "").rstrip("/")
    user_id = location.rsplit("/", 1)[-1]
    if not user_id:
        raise HTTPException(
            status_code=502,
            detail="Keycloak created the user but returned no user identifier.",
        )
    return _managed_user(await _get_user(user_id))


@router.patch("/{user_id}", response_model=ManagedUser)
async def update_user(
    user_id: str,
    updates: UpdateUserRequest,
    token_payload: dict = Depends(require_openrag_admin),
):
    changes = updates.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Provide at least one field to update.")
    if changes.get("enabled") is None:
        changes.pop("enabled", None)
    if not changes:
        raise HTTPException(status_code=400, detail="Provide at least one field to update.")

    if changes.get("enabled") is False:
        if token_payload.get("sub") == user_id:
            raise HTTPException(status_code=409, detail="You cannot disable your own account.")
        await _ensure_admin_remains(user_id)

    user = await _get_user(user_id)
    field_map = {
        "first_name": "firstName",
        "last_name": "lastName",
    }
    for field, value in changes.items():
        user[field_map.get(field, field)] = value
    await _admin_request("PUT", f"users/{quote(user_id, safe='')}", payload=user)
    return _managed_user(await _get_user(user_id))


@router.put("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_user_password(
    user_id: str,
    password_request: ResetPasswordRequest,
    _: dict = Depends(require_openrag_admin),
):
    await _admin_request(
        "PUT",
        f"users/{quote(user_id, safe='')}/reset-password",
        payload={
            "type": "password",
            "value": password_request.password,
            "temporary": password_request.temporary,
        },
    )
    return None


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: str,
    token_payload: dict = Depends(require_openrag_admin),
):
    if token_payload.get("sub") == user_id:
        raise HTTPException(status_code=409, detail="You cannot delete your own account.")
    await _ensure_admin_remains(user_id)
    await _admin_request("DELETE", f"users/{quote(user_id, safe='')}")
    return None
