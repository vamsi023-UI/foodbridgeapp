"""Encrypt and decrypt FoodBridge backups with a DPAPI-protected key.

This script is operational tooling, not part of the web application runtime.
It uses AES-256-GCM from the already-required ``cryptography`` package and
Windows DPAPI to protect the random encryption key for the current Windows
account.

Examples
--------
Create a protected key::

    python scripts/backup_crypto.py protect-key --key-file key.dpapi

Encrypt a tar archive::

    python scripts/backup_crypto.py encrypt --input backup.tar.gz \
        --key-file key.dpapi --output backup.fbenc

Decrypt it again::

    python scripts/backup_crypto.py decrypt --input backup.fbenc \
        --key-file key.dpapi --output restored.tar.gz
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import os
import secrets
from ctypes import wintypes
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"FBENC1\0"
NONCE_BYTES = 12
KEY_BYTES = 32
AAD = b"foodbridge-backup-v1"


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


_CRYPT32 = ctypes.WinDLL("crypt32", use_last_error=True)
_KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
_CRYPT32.CryptProtectData.argtypes = [
    ctypes.POINTER(_DataBlob),
    wintypes.LPCWSTR,
    ctypes.POINTER(_DataBlob),
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(_DataBlob),
]
_CRYPT32.CryptProtectData.restype = wintypes.BOOL
_CRYPT32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(_DataBlob),
    ctypes.POINTER(wintypes.LPWSTR),
    ctypes.POINTER(_DataBlob),
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(_DataBlob),
]
_CRYPT32.CryptUnprotectData.restype = wintypes.BOOL
_KERNEL32.LocalFree.argtypes = [wintypes.HLOCAL]
_KERNEL32.LocalFree.restype = wintypes.HLOCAL


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(
        len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))
    )
    return blob, buffer


def _consume_blob(blob: _DataBlob) -> bytes:
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        _KERNEL32.LocalFree(ctypes.cast(blob.pbData, wintypes.HLOCAL))


def _protect(data: bytes, description: str = "FoodBridge backup key") -> bytes:
    data_blob, _buffer = _blob(data)
    output = _DataBlob()
    if not _CRYPT32.CryptProtectData(
        ctypes.byref(data_blob),
        description,
        None,
        None,
        None,
        0,
        ctypes.byref(output),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return _consume_blob(output)


def _unprotect(data: bytes) -> bytes:
    data_blob, _buffer = _blob(data)
    output = _DataBlob()
    description = wintypes.LPWSTR()
    if not _CRYPT32.CryptUnprotectData(
        ctypes.byref(data_blob),
        ctypes.byref(description),
        None,
        None,
        None,
        0,
        ctypes.byref(output),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return _consume_blob(output)


def protect_key(key_file: Path) -> None:
    if key_file.exists():
        raise SystemExit(f"Refusing to overwrite existing key file: {key_file}")
    key = secrets.token_bytes(KEY_BYTES)
    protected = _protect(key)
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_bytes(base64.b64encode(protected))
    print(f"Protected key written: {key_file}")
    print("This key can only be unprotected by the same Windows account.")


def load_key(key_file: Path) -> bytes:
    protected = base64.b64decode(key_file.read_bytes(), validate=True)
    key = _unprotect(protected)
    if len(key) != KEY_BYTES:
        raise SystemExit("The protected key has an unexpected length.")
    return key


def encrypt_file(source: Path, key_file: Path, destination: Path) -> None:
    key = load_key(key_file)
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, source.read_bytes(), AAD)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(MAGIC + nonce + ciphertext)
    print(f"Encrypted: {source} -> {destination}")


def decrypt_file(source: Path, key_file: Path, destination: Path) -> None:
    payload = source.read_bytes()
    if not payload.startswith(MAGIC) or len(payload) <= len(MAGIC) + NONCE_BYTES:
        raise SystemExit("Not a FoodBridge encrypted backup.")
    nonce = payload[len(MAGIC) : len(MAGIC) + NONCE_BYTES]
    ciphertext = payload[len(MAGIC) + NONCE_BYTES :]
    key = load_key(key_file)
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, AAD)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(plaintext)
    print(f"Decrypted: {source} -> {destination}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    protect = subparsers.add_parser(
        "protect-key", help="Generate a random key and protect it with DPAPI."
    )
    protect.add_argument("--key-file", type=Path, required=True)

    for name, help_text in (
        ("encrypt", "Encrypt a backup file."),
        ("decrypt", "Decrypt a backup file."),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("--input", type=Path, required=True)
        command.add_argument("--key-file", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)

    return parser


def main() -> None:
    if os.name != "nt":
        raise SystemExit("DPAPI key protection is only available on Windows.")
    args = build_parser().parse_args()
    if args.command == "protect-key":
        protect_key(args.key_file)
    elif args.command == "encrypt":
        encrypt_file(args.input, args.key_file, args.output)
    elif args.command == "decrypt":
        decrypt_file(args.input, args.key_file, args.output)


if __name__ == "__main__":
    main()
