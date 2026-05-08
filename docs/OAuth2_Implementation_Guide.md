# Enterprise OAuth2 Implementation Guide: Keycloak + FastAPI on Render

This document serves as a complete technical implementation guide for setting up an enterprise-grade OAuth2 system. It features **Keycloak** as the Identity Provider (IdP) and **FastAPI** as the Resource Server, designed to be deployed for free, permanently, on **Render** using an external PostgreSQL database (like **Neon** or **Supabase**).

---

## 1. Architecture Overview

### High-Level Architecture
1. **Keycloak (Auth Server)**: Ran as a Render Web Service (Docker). Handles user registration, login interfaces, and issues JSON Web Tokens (JWTs). Connects to a persistent Postgres database (hosted freely on Neon/Supabase).
2. **FastAPI (Resource Server)**: Ran as a Render Web Service (Python). Hosts protected APIs. Verifies the integrity of Keycloak-issued tokens using OIDC Discovery and JWKS.
3. **Clients**: Web browsers (Auth Code), automated scripts (Client Credentials), or legacy apps (Password flow).

### Core Concepts
- **Authentication vs. Authorization**: Authentication (AuthN) proves *who* you are. Authorization (AuthZ) proves *what* you can do.
- **JWT (JSON Web Token)**: A cryptographically signed token containing user identity and roles (`claims`).
- **OIDC (OpenID Connect)**: A layer on top of OAuth2 that provides standard identity claims (like `.well-known/openid-configuration`).

### Grant Types Supported
1. **Authorization Code Flow (+ PKCE)**: Used by public clients like Single Page Apps (React/Angular) or mobile apps. The safest flow involving browser redirects.
2. **Client Credentials Flow**: Used for Machine-to-Machine (M2M) communication where no user is present (e.g., cron jobs, background services). Uses a `client_id` and `client_secret`.
3. **Password Grant Flow (Resource Owner Password Credentials - ROPC)**: Used to exchange user credentials (username/password) directly for a token. **Deprecated and discouraged** due to security risks, but often required for legacy enterprise compatibility.

### Architecture Diagram
```mermaid
sequenceDiagram
    participant User
    participant FastAPI (Resource)
    participant Keycloak (Auth)
    
    User->>FastAPI: GET /api/me (No Token)
    FastAPI-->>User: 401 Unauthorized
    
    User->>Keycloak: Login Request (Auth Code / Password)
    Keycloak-->>User: Returns JWT Access Token
    
    User->>FastAPI: GET /api/me (Bearer <Token>)
    FastAPI->>Keycloak: Fetches JWKS (OIDC Discovery)
    FastAPI->>FastAPI: Validates Token Signature & Expiry
    FastAPI-->>User: 200 OK (Protected Data)
```

---

## 2. Project Structure

Here is the directory structure we've generated for this project:

```text
project/
├── render.yaml               # Infrastructure-as-code for Render deployment
├── Dockerfile.keycloak       # Custom Keycloak builder for production mode
├── api/                      # FastAPI Python Source Code
│   ├── requirements.txt      # Python dependencies
│   ├── main.py               # Main application and route definitions
│   └── auth/
│       └── jwt.py            # JWT validation and RBAC middleware layer
└── docs/
    └── OAuth2_Implementation_Guide.md # This document
```

- **render.yaml**: The blueprint that tells Render how to build and link Keycloak and FastAPI.
- **Dockerfile.keycloak**: A two-stage build maximizing Keycloak's performance in production.
- **api/auth/jwt.py**: Utilizes `PyJWT` and Keycloak's `.well-known` discovery endpoint to validate token signatures perfectly natively without extra network calls per request.

---

## 3. Render & Postgres Setup

Because Render's free DB deletes itself every 30 days, we'll offload it to a permanent free tier elsewhere.

### 3.1. External Database (Neon/Supabase)
1. Go to [Neon.tech](https://neon.tech/) or [Supabase](https://supabase.com/) and create a free PostgreSQL database.
2. Get the connection string: `postgres://user:password@hostname/dbname?sslmode=require`
3. Update the `render.yaml` file, putting this URL into the `KC_DB_URL` environment variable.

*(Note: Render free instances spin down after 15 minutes of inactivity. When you hit them again, it takes ~50 seconds to warm up - this is expected behavior for free tiers).*

### 3.2. Deploying to Render
1. Push this repository to GitHub.
2. In the Render Dashboard, go to **Blueprints** -> **New Blueprint Instance**.
3. Connect your GitHub repository.
4. Render will automatically detect the `render.yaml` and provision both Keycloak and FastAPI. It assigns them free `*.onrender.com` URLs (providing automatic HTTPS, eliminating the need for `ngrok`).

---

## 4. Keycloak Setup

Once Keycloak is live on its Render URL (e.g., `https://your-keycloak.onrender.com`), log in using the Admin credentials specified in your `render.yaml` (`admin` / `secure_admin_password`).

### 4.1 Realm & Basic Setup
1. **Create Realm**: Click the "Keycloak" drop-down (top-left) -> Create Realm. Name it `myrealm`.
2. **Create Client**: Go to **Clients** -> **Create Client**.
   - Client ID: `fastapi-client`
   - Client authentication: `ON` (Needed for Client Credentials flow)
   - Authorization: `OFF` (Unless utilizing UMA, which is overkill here)
   - Save.
3. **Configure Flow Capabilities for Client**: 
   - Standard Flow (Auth Code): `ON`
   - Direct Access Grants (Password Flow): `ON`
   - Service Accounts Roles (Client Credentials): `ON`
4. **Valid Redirect URIs**: Enter `https://oauth.pstmn.io/v1/callback` for Postman testing, and `http://localhost:8000/*` for local testing.

### 4.2 Users & Roles
1. **Roles**: Go to **Realm Roles** -> Create Role. Name it `admin`.
2. **User**: Go to **Users** -> Add User. Name them `testuser`. Save.
3. Go to the new User's **Credentials** tab. Set a password and turn **Temporary** to `OFF`.
4. Go to the new User's **Role Mapping** tab and assign the `admin` role.

---

## 5. Flow Implementations

### Flow 1: OAuth2 Authorization Code Flow (+ PKCE)
This is for user-facing applications (SPAs, React).

1. **Client requests authorization** via browser redirect:
   ```http
   GET https://your-keycloak.onrender.com/realms/myrealm/protocol/openid-connect/auth
       ?client_id=fastapi-client
       &response_type=code
       &redirect_uri=https://oauth.pstmn.io/v1/callback
       &scope=openid
       &code_challenge=<PKCE_CHALLENGE>
       &code_challenge_method=S256
   ```
2. User logs in. Keycloak redirects back to callback URI with a `?code=XYZ`.
3. **Client exchanges code for tokens** (Back-channel):
   ```bash
   curl -X POST https://your-keycloak.onrender.com/realms/myrealm/protocol/openid-connect/token \
        -d "client_id=fastapi-client" \
        -d "client_secret=<YOUR_CLIENT_SECRET_FROM_KEYCLOAK>" \
        -d "grant_type=authorization_code" \
        -d "code=XYZ" \
        -d "redirect_uri=https://oauth.pstmn.io/v1/callback"
   ```

### Flow 2: OAuth2 Client Credentials (M2M)
For automated tools. No user is involved.

1. Enable "Service Accounts Roles" in Keycloak client settings.
2. Obtain token:
   ```bash
   curl -X POST https://your-keycloak.onrender.com/realms/myrealm/protocol/openid-connect/token \
        -d "client_id=fastapi-client" \
        -d "client_secret=<YOUR_CLIENT_SECRET>" \
        -d "grant_type=client_credentials"
   ```
*(Note: Since this is tied to a client, not a user, you map roles via the Client's "Service Accounts Roles" tab in Keycloak).*

### Flow 3: OAuth2 Password Grant (ROPC)
For legacy tools where providing a UI login isn't possible.

1. Obtain token by sending raw credentials:
   ```bash
   curl -X POST https://your-keycloak.onrender.com/realms/myrealm/protocol/openid-connect/token \
        -d "client_id=fastapi-client" \
        -d "client_secret=<YOUR_CLIENT_SECRET>" \
        -d "grant_type=password" \
        -d "username=testuser" \
        -d "password=testpassword"
   ```

---

## 6. OIDC Discovery & The FastAPI Integration

FastAPI verifies these tokens. By inspecting `api/auth/jwt.py`, we see standard **OIDC Discovery** in action.

1. **Discovery URL**: `https://<DOMAIN>/realms/myrealm/.well-known/openid-configuration`
2. **JWKS**: FastAPI hits the `jwks_uri` (JSON Web Key Set) found in the discovery document. This provides the public keys Keycloak uses to sign its tokens.
3. **Validation**: When a request hits `/api/me`, FastAPI mathematically verifies the token signature against the public key without needing to ask Keycloak, meaning *extremely fast validations*.

---

## 7. Security Best Practices & Troubleshooting

### Why Password Grant is Discouraged
Password Grant trains users to hand over their raw credentials to third-party applications. This violates core OAuth2 philosophy, which mandates credentials should only ever touch the central Identity Provider (`Keycloak`). It also bypasses Multi-Factor Authentication (MFA).

### Secret Management
Never commit `KC_DB_PASSWORD` or `KEYCLOAK_ADMIN_PASSWORD` to GitHub. On Render, utilize Environment Variable injection natively in the dashboard.

### Troubleshooting
- **401 Unauthorized (`Invalid Signature`)**: Your FastAPI app fetched the wrong JWKS keys. Ensure `KEYCLOAK_SERVER_URL` in your API environment points to the exact same URL Keycloak issues tokens over.
- **Redirect URI Mismatch**: The `redirect_uri` sent in the `/auth` browser URL does not perfectly string-match the configured URIs in Keycloak's Client settings.
- **Invalid Audience (`verify_aud: False`)**: Keycloak maps the `aud` (audience) claim differently than pure OAuth2 specs (it uses 'account'). We soft-disabled this in PyJWT, but in production, create a strict Audience Mapper in Keycloak for your client.

---

## 8. Enterprise & MCP Readiness
By deploying this strictly following OpenID Connect standard practices natively on public URLs via Render:
- **MCP Servers**: An MCP server can utilize the Client Credentials flow to act securely as a backend agent, passing its scopes to APIs.
- **Swagger/OpenAPI Support**: The FastAPI swagger (`/docs`) can seamlessly integrate standard OAuth2 "Authorize" buttons because OIDC Discovery covers all metadata mapping natively. 
