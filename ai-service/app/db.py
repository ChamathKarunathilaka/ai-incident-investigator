"""Local PostgreSQL connection settings shared by AI persistence stores."""
from __future__ import annotations

import os


def postgres_connection_settings() -> dict:
    settings = {
        "host": os.getenv("POSTGRES_HOST", "127.0.0.1"),
        "port": int(os.getenv("POSTGRES_PORT", "5432")),
        "dbname": os.getenv("POSTGRES_DB", "ai_incident_investigator"),
        "user": os.getenv("POSTGRES_USER", "ai_investigator"),
        "password": os.getenv("POSTGRES_PASSWORD", ""),
    }
    if not 1 <= settings['port'] <= 65535:
        raise ValueError('POSTGRES_PORT must be between 1 and 65535')
    for field in ('host', 'dbname', 'user'):
        if not settings[field].strip():
            raise ValueError(f'PostgreSQL {field} must not be blank')
    return settings
