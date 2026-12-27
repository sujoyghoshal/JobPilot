"""Small CLI helpers:  python -m app.cli hash-password | gen-keys | run [--dry-run] | backup"""
from __future__ import annotations

import getpass
import secrets
import sys


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    cmd = argv[0] if argv else "help"
    if cmd == "hash-password":
        from .security import hash_password
        pw = getpass.getpass("New admin password: ")
        if len(pw) < 10:
            print("Use at least 10 characters.")
            return 1
        if pw != getpass.getpass("Repeat: "):
            print("Passwords do not match.")
            return 1
        h = hash_password(pw)
        print(f"ADMIN_PASSWORD_HASH={h}")
        return 0
    if cmd == "gen-keys":
        from cryptography.fernet import Fernet
        print(f"SECRET_KEY={secrets.token_urlsafe(48)}")
        print(f"TOKEN_ENCRYPTION_KEY={Fernet.generate_key().decode()}")
        print(f"AUTOMATION_API_KEY={secrets.token_urlsafe(32)}")
        return 0
    if cmd == "run":
        from .main import init_db
        from .services.pipeline import run_pipeline
        init_db()
        print(run_pipeline("manual", dry_run="--dry-run" in argv, force=True))
        return 0
    if cmd == "backup":
        from .services.backup import create_backup
        print(create_backup())
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
