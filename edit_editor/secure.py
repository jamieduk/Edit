"""Password hashing and PIN (password) based encryption helpers.

Everything in this module is implemented with the Python standard library only
(``hashlib``, ``hmac``, ``secrets``) so exporting / importing encrypted
settings and skills works on every platform without extra dependencies.

Design
------
Passwords are never stored.  What is stored is a *salted* PBKDF2-HMAC-SHA256
hash of the password-derived key material, plus a per-password random salt::

    {"algo": "pbkdf2_hmac_sha256", "iterations": N, "salt": b64, "hash": hex}

Verifying a password re-derives the same hash and compares it with
``hmac.compare_digest`` (constant time), so "is this the right password?" is
answered by comparing hashes, never by comparing plaintext.

Encryption uses the same derivation so that the very same password that was
used to encrypt is the one that decrypts:

    enc_key, mac_key = PBKDF2-HMAC-SHA256(password, salt, iterations)

    ciphertext = plaintext XOR HMAC-SHA256(enc_key, "ctr" || counter)   (CTR mode)
    tag        = HMAC-SHA256(mac_key, "mac" || salt || ciphertext)      (encrypt-then-MAC)

The envelope also carries ``key_check`` (a SHA-256 of the derived key pair) so a
wrong password can be rejected *before* any decryption is attempted, which lets
the UI say "incorrect password" instead of "corrupt data".
"""

import base64
import binascii
import hashlib
import hmac
import json
import os
import time

KDF_NAME="pbkdf2_hmac_sha256"
CIPHER_NAME="hmac_sha256_ctr"
MAC_NAME="hmac_sha256"
ENVELOPE_FORMAT="edit-editor-encrypted"
ENVELOPE_VERSION=1

DEFAULT_ITERATIONS=210000
MIN_ITERATIONS=10000
SALT_BYTES=16
KEY_BYTES=32
MIN_PASSWORD_LENGTH=4


class SecureError(Exception):
    """Base class for all failures raised by this module."""


class WrongPassword(SecureError):
    """The supplied password does not match the hash / key check."""


class CorruptData(SecureError):
    """The payload is malformed, truncated or has been tampered with."""


class PasswordRequired(SecureError):
    """The data is encrypted but no password was supplied."""


# --------------------------------------------------------------------------- #
# Encoding helpers
# --------------------------------------------------------------------------- #
def _b64e(raw):
    return base64.b64encode(raw).decode("ascii")


def _b64d(text):
    try:
        return base64.b64decode(str(text).encode("ascii"), validate=False)
    except (binascii.Error, ValueError, TypeError) as exc:
        raise CorruptData("Invalid base64 payload: %s" % exc)


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_salt(size=SALT_BYTES):
    return os.urandom(int(size))


# --------------------------------------------------------------------------- #
# Password hashing / verification
# --------------------------------------------------------------------------- #
def derive_key_material(password, salt, iterations=DEFAULT_ITERATIONS):
    """Return (enc_key, mac_key) derived from ``password`` and ``salt``."""
    if password is None:
        raise PasswordRequired("A password is required.")
    password=str(password)
    if not password:
        raise PasswordRequired("A password is required.")
    iterations=max(MIN_ITERATIONS, int(iterations or DEFAULT_ITERATIONS))
    raw=hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes(salt), iterations, dklen=KEY_BYTES*2
    )
    return raw[:KEY_BYTES], raw[KEY_BYTES:]


def key_check(enc_key, mac_key):
    """A stable hash of the password-derived key pair (never the password)."""
    return hashlib.sha256(b"edit-editor:verify:" + enc_key + mac_key).hexdigest()


def hash_password(password, iterations=DEFAULT_ITERATIONS, salt=None):
    """Return a salted hash record for ``password``.  The password is not stored."""
    iterations=max(MIN_ITERATIONS, int(iterations or DEFAULT_ITERATIONS))
    salt=bytes(salt) if salt is not None else new_salt()
    enc_key, mac_key=derive_key_material(password, salt, iterations)
    return {
        "algo": KDF_NAME,
        "iterations": iterations,
        "salt": _b64e(salt),
        "hash": key_check(enc_key, mac_key),
        "created": _now()
    }


def verify_password(password, record):
    """True when ``password`` matches the stored hash record. Constant time compare."""
    if not isinstance(record, dict):
        return False
    salt_text=record.get("salt")
    digest=record.get("hash")
    if not salt_text or not digest:
        return False
    try:
        salt=_b64d(salt_text)
        iterations=int(record.get("iterations", DEFAULT_ITERATIONS))
    except (CorruptData, ValueError, TypeError):
        return False
    if not password:
        return False
    try:
        enc_key, mac_key=derive_key_material(password, salt, iterations)
    except SecureError:
        return False
    return hmac.compare_digest(key_check(enc_key, mac_key), str(digest))


# --------------------------------------------------------------------------- #
# Symmetric encryption
# --------------------------------------------------------------------------- #
def _keystream_xor(data, enc_key):
    out=bytearray(len(data))
    counter=0
    pos=0
    while pos < len(data):
        block=hmac.new(enc_key, b"ctr" + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        chunk=data[pos:pos+len(block)]
        out[pos:pos+len(chunk)]=bytes(a ^ b for a, b in zip(chunk, block))
        pos += len(chunk)
        counter += 1
    return bytes(out)


def _mac(mac_key, salt, ciphertext):
    return hmac.new(mac_key, b"mac" + bytes(salt) + ciphertext, hashlib.sha256).digest()


def encrypt_bytes(data, password, iterations=DEFAULT_ITERATIONS):
    """Encrypt ``data`` (bytes) with ``password`` and return an envelope dict."""
    if not isinstance(data, (bytes, bytearray)):
        raise SecureError("encrypt_bytes() expects bytes.")
    iterations=max(MIN_ITERATIONS, int(iterations or DEFAULT_ITERATIONS))
    salt=new_salt()
    enc_key, mac_key=derive_key_material(password, salt, iterations)
    ciphertext=_keystream_xor(bytes(data), enc_key)
    return {
        "format": ENVELOPE_FORMAT,
        "version": ENVELOPE_VERSION,
        "crypto": {
            "kdf": KDF_NAME,
            "iterations": iterations,
            "salt": _b64e(salt),
            "cipher": CIPHER_NAME,
            "mac": MAC_NAME,
            "key_check": key_check(enc_key, mac_key)
        },
        "ciphertext": _b64e(ciphertext),
        "tag": _b64e(_mac(mac_key, salt, ciphertext)),
        "created": _now()
    }


def decrypt_bytes(envelope, password):
    """Decrypt an envelope produced by :func:`encrypt_bytes`.

    Raises :class:`PasswordRequired`, :class:`WrongPassword` or
    :class:`CorruptData` on failure.  The password is checked against the
    stored key-check hash first, then the MAC, before decryption.
    """
    if not isinstance(envelope, dict):
        raise CorruptData("Encrypted payload is not a valid envelope.")
    if envelope.get("format") not in (None, ENVELOPE_FORMAT):
        raise CorruptData("Unknown encrypted payload format.")
    if not password:
        raise PasswordRequired("This data is encrypted. Enter the password (PIN) to continue.")
    crypto=envelope.get("crypto") or {}
    salt_text=crypto.get("salt")
    cipher_text=envelope.get("ciphertext")
    tag_text=envelope.get("tag")
    if not salt_text or cipher_text is None or not tag_text:
        raise CorruptData("Encrypted payload is incomplete.")
    try:
        salt=_b64d(salt_text)
        iterations=int(crypto.get("iterations", DEFAULT_ITERATIONS))
    except (CorruptData, ValueError, TypeError) as exc:
        raise CorruptData("Encrypted payload has invalid KDF parameters: %s" % exc)
    enc_key, mac_key=derive_key_material(password, salt, iterations)
    expected=crypto.get("key_check")
    if expected and not hmac.compare_digest(key_check(enc_key, mac_key), str(expected)):
        raise WrongPassword("Incorrect password.")
    ciphertext=_b64d(cipher_text)
    tag=_b64d(tag_text)
    if not hmac.compare_digest(_mac(mac_key, salt, ciphertext), tag):
        raise WrongPassword("Incorrect password or the encrypted data was modified.")
    return _keystream_xor(ciphertext, enc_key)


def encrypt_json(obj, password, iterations=DEFAULT_ITERATIONS):
    """Encrypt a JSON-serialisable object and return an envelope dict."""
    raw=json.dumps(obj, ensure_ascii=False, sort_keys=False).encode("utf-8")
    return encrypt_bytes(raw, password, iterations=iterations)


def decrypt_json(envelope, password):
    """Decrypt an envelope created by :func:`encrypt_json` back to Python data."""
    raw=decrypt_bytes(envelope, password)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CorruptData("Decrypted payload is not valid JSON: %s" % exc)


def is_envelope(obj):
    """True when ``obj`` looks like an encrypted envelope produced here."""
    return isinstance(obj, dict) and obj.get("format")==ENVELOPE_FORMAT and "ciphertext" in obj


def looks_encrypted(text):
    """True when a JSON string is an encrypted bundle/envelope."""
    if not text:
        return False
    try:
        obj=json.loads(text)
    except Exception:
        return False
    if is_envelope(obj):
        return True
    if isinstance(obj, dict):
        return bool(obj.get("encrypted")) or is_envelope(obj.get("payload"))
    return False

# --------------------------------------------------------------------------- #
# Password rotation (change the password without breaking anything)
# --------------------------------------------------------------------------- #
def reencrypt_envelope(envelope, old_password, new_password, iterations=None):
    """Decrypt ``envelope`` with the old password and re-encrypt with the new one.

    The plaintext never touches disk: it is decrypted in memory with the old
    password and immediately re-encrypted with the new one, so existing
    encrypted data keeps working after a password change.
    """
    raw=decrypt_bytes(envelope, old_password)
    steps=int(iterations or (envelope.get("crypto") or {}).get("iterations") or DEFAULT_ITERATIONS)
    return encrypt_bytes(raw, new_password, iterations=steps)


def rotate_password(obj, old_password, new_password):
    """Recursively re-encrypt every envelope nested inside ``obj``.

    Returns ``(new_obj, count)`` where ``count`` is how many envelopes were
    rotated.  Non-envelope values are copied through untouched.
    """
    if not new_password:
        raise PasswordRequired("A new password is required.")
    if isinstance(obj, dict):
        if is_envelope(obj):
            return reencrypt_envelope(obj, old_password, new_password), 1
        out={}
        total=0
        for key, value in obj.items():
            rotated, count=rotate_password(value, old_password, new_password)
            out[key]=rotated
            total += count
        return out, total
    if isinstance(obj, (list, tuple)):
        out=[]
        total=0
        for item in obj:
            rotated, count=rotate_password(item, old_password, new_password)
            out.append(rotated)
            total += count
        return out, total
    return obj, 0


def count_envelopes(obj):
    """How many encrypted envelopes are nested inside ``obj``."""
    if isinstance(obj, dict):
        if is_envelope(obj):
            return 1
        return sum(count_envelopes(value) for value in obj.values())
    if isinstance(obj, (list, tuple)):
        return sum(count_envelopes(item) for item in obj)
    return 0
