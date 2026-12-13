#!/bin/sh
# Load the demo into a running stack: one account per role, and the complaint about the
# PKR 45,000 transfer that HBL never confirmed. Safe to run again.
set -eu
cd "$(dirname "$0")/.."

[ -f .env ] && . ./.env
: "${CROW_DEMO_PASSWORD:?set CROW_DEMO_PASSWORD in .env (12+ characters, a letter and a digit)}"

add_user() {
	printf '%s\n' "$CROW_DEMO_PASSWORD" |
		docker compose exec -T api python -m app.auth.add_user "$1" "$2" "$3" ||
		true # Already there.
}

echo "Waiting for the API..."
until docker compose exec -T api python -c \
	"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz')" 2>/dev/null; do
	sleep 2
done

add_user officer@kestrelpay.example "Hira Javed" officer
add_user senior@kestrelpay.example "Bilal Ahmed" senior_approver
add_user compliance@kestrelpay.example "Sana Malik" compliance_manager
add_user admin@kestrelpay.example "Usman Tariq" administrator

# The API reads the payment sources every 15 seconds; give it one round first.
sleep 20
docker compose exec -T api python -m app.mocks.complain \
	--api http://127.0.0.1:8000 --sources http://mocks:8001

echo "Done. Sign in as officer@kestrelpay.example with CROW_DEMO_PASSWORD."
