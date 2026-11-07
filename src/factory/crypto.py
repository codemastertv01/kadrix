from cryptography.fernet import Fernet, InvalidToken

from factory.settings import get_settings


class CryptoError(RuntimeError):
    pass


def _fernet(key: str | None = None) -> Fernet:
    key = key or get_settings().fernet_key
    if not key:
        raise CryptoError("FERNET_KEY .env da yo'q. `factory doctor` ni ko'ring.")
    return Fernet(key.encode())


def encrypt(plain: str, key: str | None = None) -> str:
    return _fernet(key).encrypt(plain.encode()).decode()


def decrypt(token: str, key: str | None = None) -> str:
    try:
        return _fernet(key).decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise CryptoError("Tokenni ochib bo'lmadi (FERNET_KEY o'zgarganmi?)") from e
