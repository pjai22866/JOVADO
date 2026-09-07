#!/bin/zsh
set -eu

project_dir="${0:A:h}"
dashboard_url="http://localhost:3010/chart-intelligence?symbol=RELIANCE"

cd "$project_dir"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker was not found. Install or open Docker Desktop, then run this file again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Starting Docker Desktop..."
  open -a Docker
  for attempt in {1..60}; do
    if docker info >/dev/null 2>&1; then
      break
    fi
    sleep 2
  done
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker Desktop did not become ready. Open it manually, wait for it to finish starting, and try again."
  read -k 1 "?Press any key to close..."
  exit 1
fi

echo "Starting JOVADO at the permanent local address..."
docker compose up --build -d

for attempt in {1..60}; do
  if curl -fsS "http://localhost:8020/health" >/dev/null 2>&1 && curl -fsS "http://localhost:3010" >/dev/null 2>&1; then
    echo "JOVADO is ready. Keep this link bookmarked; future code updates load here after refresh."
    open "$dashboard_url"
    exit 0
  fi
  sleep 2
done

echo "JOVADO is still starting. Wait a moment, then open:"
echo "$dashboard_url"
read -k 1 "?Press any key to close..."
