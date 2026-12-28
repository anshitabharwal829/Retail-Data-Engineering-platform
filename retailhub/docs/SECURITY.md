# Security

## Response headers

`backend/app/security_headers.py` adds these to every API response, errors included:

| Header | Value |
| --- | --- |
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'` |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains`, only when `ENABLE_HSTS=true` (off by default) |

- **API docs pages** (`/docs`, `/redoc`) get a looser CSP that allows the CDN that Swagger UI and ReDoc load from, and their inline start-up script. Every other header is the same.
- **HSTS is off locally.** A browser remembers HSTS for a year, so turning it on over plain-http localhost would lock the site out. Turn it on only behind HTTPS.
- **The Vite dev server** (`:5173`) serves the website pages and does not add these headers. They apply to everything the API returns, including `/api` calls made through Vite. A production web server for the built frontend should send the same set (part of the deferred deployment work).

Tests: `backend/tests/test_security_headers.py`.

## Other protections already in place

- Passwords hashed with bcrypt; JWT access tokens last 15 minutes; refresh tokens rotate and live in `HttpOnly`, `SameSite=Strict` cookies (`Secure` outside local dev).
- Rate limits on login, sign-up and checkout (Redis); see the README.
- Pydantic on every endpoint, Zod on every form, and only ORM or bound-parameter SQL.
- No secrets in code: everything comes from `.env`, which git ignores.
- Exports never contain `password_hash`.

## Dependency audit, 2026-12-28

| Check | Command | Result |
| --- | --- | --- |
| Python packages (app and dev tools) | `pip-audit -r requirements-dev.txt` | No known vulnerabilities |
| Python image (installed environment) | `pip-audit` inside the backend image | Was 12 advisories in `pip` 25.0.1 from the `python:3.12-slim` base image. **Fixed:** the Dockerfile now upgrades pip (26.3.1). Now: no known vulnerabilities |
| npm, production dependencies | `npm audit --omit=dev` | 0 vulnerabilities |
| npm, all dependencies | `npm audit` | Was 5 (2 critical, 2 high, 1 moderate), all in test tooling. **Fixed** by upgrading (below). Now: 0 vulnerabilities |

Upgrades made for the npm findings (development dependencies only; nothing shipped to the browser changed):

| Package | Was | Now | Advisories it removed |
| --- | --- | --- | --- |
| `vitest` | 3.2.7 | 5.1.2 | `tinypool` prototype pollution leading to code execution (critical, GHSA-5gmw-xhrv-c9v3, GHSA-85c8-ppgw-ccpr); `@vitest/mocker` path traversal and mock injection (moderate, GHSA-82fw-gwwq-j7x9, GHSA-qxg6-89mg-rqv8) |
| `jsdom` | 26.1.0 | 31.3.0 | `parse5` denial of service (high, GHSA-wp8c-jm64-5g84) |

All 63 frontend tests, the type check and lint pass on the new versions.

**Deferred:** nothing. No known critical, high, moderate or low vulnerabilities remain.

### Running the audit again

```bash
# Python: a throwaway container, so the running backend is not changed
docker compose run --rm --no-deps -u root backend sh -c \
  "pip install -q pip-audit && pip-audit -r requirements-dev.txt && pip-audit"
# npm
docker compose exec frontend npm audit
```
