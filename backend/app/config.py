import os, warnings

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./pharmetix.db")
JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_MINUTES = int(os.getenv("JWT_MINUTES", "480"))
# 32-byte urlsafe base64 key used to encrypt provider API keys at rest
FIELD_ENCRYPTION_KEY = os.getenv("FIELD_ENCRYPTION_KEY", "")
ENV = os.getenv("APP_ENV", "development")

if not JWT_SECRET:
    if ENV == "production":
        raise RuntimeError("JWT_SECRET must be set in production")
    warnings.warn("JWT_SECRET not set: using an insecure development secret")
    JWT_SECRET = "dev-only-insecure-secret-change-me-0123456789"

BCRYPT_ROUNDS = int(os.getenv("BCRYPT_ROUNDS", "12"))
