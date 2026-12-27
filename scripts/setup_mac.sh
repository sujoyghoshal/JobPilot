#!/usr/bin/env bash
# One-time setup on macOS: creates .env with freshly generated secrets and your admin password hash.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  echo ".env already exists; leaving it untouched. Delete it first to regenerate."
  exit 0
fi
command -v python3 >/dev/null || { echo "python3 not found. Install Xcode Command Line Tools: xcode-select --install"; exit 1; }

read -r -s -p "Choose an admin password (min 10 chars): " PW; echo
read -r -s -p "Repeat password: " PW2; echo
[[ "$PW" == "$PW2" ]] || { echo "Passwords do not match"; exit 1; }
[[ ${#PW} -ge 10 ]] || { echo "Password too short"; exit 1; }

JOBPILOT_PW="$PW" python3 - <<'PY'
import base64, hashlib, os, re, secrets
pw = os.environ["JOBPILOT_PW"]
salt = secrets.token_hex(16)
digest = base64.b64encode(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 390000)).decode()
values = {
    "SECRET_KEY": secrets.token_urlsafe(48),
    "TOKEN_ENCRYPTION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
    "AUTOMATION_API_KEY": secrets.token_urlsafe(32),
    "ADMIN_PASSWORD_HASH": f"pbkdf2_sha256:390000:{salt}:{digest}",
}
text = open(".env.example").read()
for k, v in values.items():
    text = re.sub(rf"^{k}=.*$", f"{k}={v}", text, flags=re.M)
open(".env", "w").write(text)
os.chmod(".env", 0o600)
PY
unset PW PW2
mkdir -p data secrets
chmod 700 secrets
echo "✔ .env created (permissions 600). Next steps:"
echo "  1. Put your Google OAuth client JSON at secrets/google_client_secret.json (README → Google setup)"
echo "  2. docker compose up -d --build      (or scripts/run_local.sh without Docker)"
echo "  3. Open http://localhost:5173 and sign in as 'admin'"
