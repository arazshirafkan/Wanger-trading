#!/bin/sh
# Creates .env from .env.example with random secrets. Never overwrites an existing .env.
set -eu
cd "$(dirname "$0")/.."
if [ -e .env ]; then echo ".env already exists; left unchanged"; exit 0; fi
random() { od -An -N32 -tx1 /dev/urandom | tr -d ' \n'; }
umask 077
sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(random)/" \
    -e "s/^WANGER_SECRET_KEY=$/WANGER_SECRET_KEY=$(random)/" .env.example > .env
echo "wrote .env"
