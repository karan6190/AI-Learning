# Security standard

## Password hashing
Passwords must be hashed with PBKDF2-SHA256 using at least 200,000 iterations and a random
16-byte salt. Use app.users.hash_password; never store or log a plain-text password.

## Reset tokens
Password-reset tokens must be created with secrets.token_urlsafe(32), expire after 30 minutes,
and work only once. Always compare times in UTC.

## Rate limiting of auth endpoints
Login and password-reset endpoints must be rate-limited to 5 requests per 15 minutes per
email address. Return status 429 when the limit is hit.

## Secrets in logs
Never print or log tokens, passwords or API keys, not even in debug messages.
