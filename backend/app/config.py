"""Application settings loaded from environment variables / ``backend/.env``."""
from __future__ import annotations

import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("spamguard.config")

BACKEND_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"

GMAIL_READONLY = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_MODIFY = "https://www.googleapis.com/auth/gmail.modify"

<<<<<<< HEAD
# Used only when neither SECRET_KEY nor the local persistent key file is available.
_PERSISTED_SECRET_FILE = BACKEND_DIR / ".gmail-secret-key"
=======
# Persist the fallback encryption key when SECRET_KEY is not configured.
_SECRET_KEY_PATH = BACKEND_DIR / "data" / ".secret-key"


def _get_persistent_secret() -> str:
    """Create and reuse a local fallback key for encrypted Gmail tokens."""
    _SECRET_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        if _SECRET_KEY_PATH.exists():
            key = _SECRET_KEY_PATH.read_text(encoding="utf-8").strip()
            if key:
                return key
        key = secrets.token_urlsafe(48)
        _SECRET_KEY_PATH.write_text(key, encoding="utf-8")
        return key
    except OSError:
        logger.warning("Could not persist SECRET_KEY fallback; Gmail connections may reset on restart.")
        return secrets.token_urlsafe(32)
>>>>>>> 3d0616339118e7ff13562fdc80f79db4526fc7d6


class Settings(BaseSettings):
    """Runtime configuration. Every secret comes from the environment, never from code."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        protected_namespaces=("settings_",),
    )

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/gmail/callback"
    secret_key: str = ""
    model_path: str = "models/model.pkl"
    dataset_path: str = "data/emails.csv"
    allowed_origins: str = "http://localhost:8000,http://localhost:5173"
    database_url: str = ""
    enable_gmail_labeling: bool = False

    @property
    def origins(self) -> list[str]:
        """Parsed CORS origins."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def effective_secret_key(self) -> str:
<<<<<<< HEAD
        """SECRET_KEY, or a generated key persisted outside git."""
        if self.secret_key:
            return self.secret_key
        try:
            if _PERSISTED_SECRET_FILE.exists():
                key = _PERSISTED_SECRET_FILE.read_text(encoding="utf-8").strip()
                if key:
                    return key
            key = secrets.token_urlsafe(48)
            _PERSISTED_SECRET_FILE.write_text(key, encoding="utf-8")
            logger.info("Generated and persisted a local Gmail token encryption key.")
            return key
        except OSError as exc:
            logger.warning("Could not persist the Gmail token encryption key: %s", exc)
            key = secrets.token_urlsafe(48)
            return key
=======
        """SECRET_KEY, or a persisted local key (with a warning) when unset."""
        if self.secret_key:
            return self.secret_key
        logger.warning("SECRET_KEY is not set; using the persisted local key.")
        return _get_persistent_secret()
>>>>>>> 3d0616339118e7ff13562fdc80f79db4526fc7d6

    @property
    def gmail_scopes(self) -> list[str]:
        """OAuth scopes to request."""
        scopes = [GMAIL_READONLY]
        if self.enable_gmail_labeling:
            scopes.append(GMAIL_MODIFY)
        return scopes

    @property
    def gmail_configured(self) -> bool:
        """True when Google OAuth credentials are present."""
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def model_file(self) -> Path:
        """Absolute path of the model pickle."""
        return self.resolve_path(self.model_path)

    @property
    def dataset_file(self) -> Path:
        """Absolute path of the training CSV."""
        return self.resolve_path(self.dataset_path)

    @property
    def db_url(self) -> str:
        """SQLAlchemy URL; defaults to ``backend/data/spamguard.db``."""
        if self.database_url:
            return self.database_url
        (BACKEND_DIR / "data").mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(BACKEND_DIR / 'data' / 'spamguard.db').as_posix()}"

    @staticmethod
    def resolve_path(value: str) -> Path:
        """Resolve a possibly relative path against the backend directory."""
        p = Path(value).expanduser()
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    def env_status(self) -> dict[str, bool]:
        """Which variables are set (never their values)."""
        return {
            "GOOGLE_CLIENT_ID": bool(self.google_client_id),
            "GOOGLE_CLIENT_SECRET": bool(self.google_client_secret),
            "GOOGLE_REDIRECT_URI": bool(os.environ.get("GOOGLE_REDIRECT_URI")) or self.google_redirect_uri != "http://localhost:8000/gmail/callback",
            "SECRET_KEY": bool(self.secret_key),
            "MODEL_PATH": bool(os.environ.get("MODEL_PATH")) or self.model_path != "models/model.pkl",
            "DATASET_PATH": bool(os.environ.get("DATASET_PATH")) or self.dataset_path != "data/emails.csv",
            "ALLOWED_ORIGINS": bool(os.environ.get("ALLOWED_ORIGINS")),
            "ENABLE_GMAIL_LABELING": self.enable_gmail_labeling,
        }


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    s = Settings()
    if s.google_redirect_uri.startswith("http://"):
        # oauthlib refuses plain HTTP otherwise; acceptable for localhost development only.
        os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")
    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
    return s
