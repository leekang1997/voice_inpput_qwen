#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_DIR="${HOME}/.config/systemd/user"
SERVICE_FILE="${SERVICE_DIR}/fun-asr-nano-local-ptt.service"

mkdir -p "${SERVICE_DIR}"
sed "s#__PROJECT_ROOT__#${ROOT}#g" \
  "${ROOT}/systemd/fun-asr-nano-local-ptt.service.template" > "${SERVICE_FILE}"

systemctl --user daemon-reload
systemctl --user enable --now fun-asr-nano-local-ptt.service
systemctl --user --no-pager --full status fun-asr-nano-local-ptt.service | sed -n '1,60p'
