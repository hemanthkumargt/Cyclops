"""
KeyManager: encrypted storage for per-session API keys.
Uses Fernet symmetric encryption so keys are never stored in plaintext,
even in the in-memory demo store.
"""

import os
from cryptography.fernet import Fernet


class KeyManager:
    def __init__(self):
        # In production this comes from a secrets manager (AWS KMS / GCP Secret Manager),
        # not an env var. Kept simple here for the demo build.
        secret = os.environ.get("CYCLOPS_ENCRYPTION_KEY")
        if not secret:
            secret = Fernet.generate_key().decode()
        self._fernet = Fernet(secret.encode() if isinstance(secret, str) else secret)
        self._store = {}  # {(session_id, provider): encrypted_key_bytes}

    def store_key(self, session_id: str, provider: str, api_key: str):
        encrypted = self._fernet.encrypt(api_key.encode())
        self._store[(session_id, provider)] = encrypted

    def get_key(self, session_id: str, provider: str) -> str | None:
        encrypted = self._store.get((session_id, provider))
        if not encrypted:
            return None
        return self._fernet.decrypt(encrypted).decode()

    def revoke_key(self, session_id: str, provider: str):
        self._store.pop((session_id, provider), None)
