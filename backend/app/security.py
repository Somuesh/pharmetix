import datetime as dt
import bcrypt, jwt
from cryptography.fernet import Fernet
from . import config

def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt(rounds=config.BCRYPT_ROUNDS)).decode()

def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode(), h.encode())
    except ValueError:
        return False

def make_token(user_id: int) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=config.JWT_MINUTES)
    return jwt.encode({"sub": str(user_id), "exp": exp}, config.JWT_SECRET, algorithm="HS256")

def read_token(tok: str) -> int | None:
    try:
        return int(jwt.decode(tok, config.JWT_SECRET, algorithms=["HS256"])["sub"])
    except Exception:
        return None

def _fernet() -> Fernet:
    if not config.FIELD_ENCRYPTION_KEY:
        raise RuntimeError("FIELD_ENCRYPTION_KEY is not set; provider API keys cannot be stored")
    return Fernet(config.FIELD_ENCRYPTION_KEY.encode())

def encrypt(s: str) -> str:
    return _fernet().encrypt(s.encode()).decode()

def decrypt(s: str) -> str:
    return _fernet().decrypt(s.encode()).decode()
