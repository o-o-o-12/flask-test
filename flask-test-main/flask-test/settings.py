"""Deployment settings; credentials belong in the process environment."""

import os
import secrets

SECRET_KEY = os.environ.get("SAFEGUARD_SECRET_KEY") or secrets.token_hex(32)

db_config = {
    "host": os.environ.get("SAFEGUARD_DB_HOST", "localhost"),
    "port": int(os.environ.get("SAFEGUARD_DB_PORT", "3306")),
    "user": os.environ.get("SAFEGUARD_DB_USER", "root"),
    "password": os.environ.get("SAFEGUARD_DB_PASSWORD", ""),
    "database": os.environ.get("SAFEGUARD_DB_NAME", "auditing"),
    "connection_timeout": 5,
}
