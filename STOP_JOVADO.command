#!/bin/zsh
set -eu

project_dir="${0:A:h}"
cd "$project_dir"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker was not found."
  read -k 1 "?Press any key to close..."
  exit 1
fi

docker compose stop
echo "JOVADO stopped. Saved PostgreSQL data was preserved."

