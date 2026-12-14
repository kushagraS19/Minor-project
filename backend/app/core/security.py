from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

# Configure Argon2 password hashing
password_hasher = PasswordHash((Argon2Hasher(),))


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return password_hasher.hash(password)
