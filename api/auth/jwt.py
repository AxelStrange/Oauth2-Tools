import os
import requests
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from jwt import PyJWKClient

# Configuration
KEYCLOAK_SERVER_URL = os.getenv("KEYCLOAK_SERVER_URL", "http://localhost:8080")
KEYCLOAK_REALM = os.getenv("KEYCLOAK_REALM", "myrealm")
CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "fastapi-client")

# OIDC Discovery endpoints
OIDC_DISCOVERY_URL = f"{KEYCLOAK_SERVER_URL}/realms/{KEYCLOAK_REALM}/.well-known/openid-configuration"
ISSUER_URL = f"{KEYCLOAK_SERVER_URL}/realms/{KEYCLOAK_REALM}"

# Initialize the token bearer scheme
security = HTTPBearer()

# Cache the JWKS client to avoid fetching keys on every request
try:
    discovery_response = requests.get(OIDC_DISCOVERY_URL, timeout=10)
    discovery_data = discovery_response.json()
    JWKS_URI = discovery_data.get("jwks_uri")
    if not JWKS_URI:
        raise ValueError("jwks_uri not found in OIDC discovery document")
    jwks_client = PyJWKClient(JWKS_URI)
except Exception as e:
    print(f"Warning: Could not fetch OIDC discovery data. {e}")
    jwks_client = None

def verify_token(credentials: HTTPAuthorizationCredentials = Security(security)):
    """
    Validate the incoming JWT token against Keycloak's JWKS.
    """
    token = credentials.credentials
    if not jwks_client:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="JWKS client not initialized properly.",
        )
    
    try:
        # Get the signing key from the token headers
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        
        # Decode and validate the token
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience="account", # Keycloak often uses 'account' as audience for access tokens unless mapped
            issuer=ISSUER_URL,
            options={"verify_aud": False} # Disable pure Audience validation for simplicity, but enforce Issuer
        )
        return payload
        
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )

def require_role(role_name: str):
    """
    A dependency to enforce fine-grained role-based access control.
    """
    def role_checker(token_payload: dict = Security(verify_token)):
        # Extract realm roles
        realm_roles = token_payload.get("realm_access", {}).get("roles", [])
        if role_name not in realm_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Requires '{role_name}' role.",
            )
        return token_payload
    return role_checker
