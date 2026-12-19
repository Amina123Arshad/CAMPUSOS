# Security, Privacy and Role-Based Access

## Authentication

- Passwords are stored using Argon2id.
- Session and CSRF values are cryptographically random.
- Session and CSRF values are hashed in database storage.
- Cookies are HTTP-only and Lax; secure-cookie behavior is environment
  controlled.
- Logout revokes the server-side session.
- Expired and revoked sessions are rejected.

## Authorization

Protected routes use server-derived session identity and role dependencies:

- Students can access only their own applications and attendance.
- Reviewers can operate only within their assigned department.
- Reviewers cannot make final application or booking decisions.
- Administrators have final application and booking decision authority.
- Individual attendance detail is limited to the owning reviewer.
- Administrator attendance output is aggregate.

## Request protection

- Pydantic request models validate input and lengths.
- State-changing operations require CSRF and Origin validation.
- Request-body size limits are enforced.
- Public certificate verification is bounded and minimized.
- CSV exports escape formula-bearing values.
- Security headers include CSP and production-only HSTS.

## Privacy

- Public certificate verification returns minimal metadata.
- Application summaries minimize context and exclude passwords, session tokens,
  CSRF tokens and unnecessary personal fields.
- Audit responses use sanitized metadata.
- Generated AI text is rendered as text rather than executable HTML.
- Gemini credentials remain server-side.

## Limitations

The project has not completed:

- A formal penetration test.
- Formal screen-reader or contrast certification.
- A proven external multi-worker deployment.
- A live Gemini call.
- Fine-grained prompt-injection guarantees beyond the documented layered
  controls.

The current process-local rate limiters and SQLite design are appropriate for
the documented local single-instance demonstration, not for a proven public
production deployment.
