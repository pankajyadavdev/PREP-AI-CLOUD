import hashlib
import hmac
import secrets


def _digest(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), rounds).hex()


def hash_password(password):
    salt = secrets.token_hex(16)
    return f"600000${salt}${_digest(password, salt, 600000)}"


def verify_password(password, stored):
    try:
        parts = stored.split("$")
        if len(parts) == 2:  # Original PrepAI records
            salt, saved = parts
            rounds = 120000
        else:
            count, salt, saved = parts
            rounds = int(count)
        return 100000 <= rounds <= 1000000 and hmac.compare_digest(_digest(password, salt, rounds), saved)
    except (TypeError, ValueError, AttributeError):
        return False
