from fastapi import FastAPI, Depends, Security
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from api.auth.jwt import verify_token, require_role

app = FastAPI(
    title="OAuth2 Protected Resource Server",
    description="FastAPI application protected by Keycloak OAuth2",
    version="1.0.0",
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, restrict this to your specific frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class UserInfo(BaseModel):
    sub: str
    preferred_username: str
    roles: list[str]

@app.get("/")
def public_endpoint():
    """Public endpoint, no authentication required."""
    return {"message": "Welcome to the API. This endpoint is public."}

@app.get("/api/me", response_model=UserInfo)
def protected_user_endpoint(token_payload: dict = Security(verify_token)):
    """
    Protected endpoint. Requires a valid JWT token.
    Extracts user information directly from the token payload.
    """
    roles = token_payload.get("realm_access", {}).get("roles", [])
    return UserInfo(
        sub=token_payload.get("sub", ""),
        preferred_username=token_payload.get("preferred_username", "unknown"),
        roles=roles
    )

@app.get("/api/admin")
def protected_admin_endpoint(token_payload: dict = Depends(require_role("admin"))):
    """
    Highly protected endpoint. Requires a valid JWT AND the 'admin' realm role.
    """
    return {
        "message": "Welcome to the admin dashboard, you have the required 'admin' role!",
        "admin_data": "Secret business metrics",
        "username": token_payload.get("preferred_username")
    }
