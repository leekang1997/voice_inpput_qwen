#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="fun-asr-nano-local-ptt.service"
SERVICE_FILE="${HOME}/.config/systemd/user/${SERVICE_NAME}"
BACKUP_DIR="${HOME}/.config/systemd/user/disabled-backups"

systemctl --user disable --now "${SERVICE_NAME}" || true

mkdir -p "${BACKUP_DIR}"
if [ -e "${SERVICE_FILE}" ] && [ ! -L "${SERVICE_FILE}" ]; then
  mv "${SERVICE_FILE}" "${BACKUP_DIR}/${SERVICE_NAME}.$(date +%Y%m%d-%H%M%S).disabled"
fi

systemctl --user daemon-reload
systemctl --user mask "${SERVICE_NAME}"
systemctl --user daemon-reload

systemctl --user is-enabled "${SERVICE_NAME}" || true
systemctl --user is-active "${SERVICE_NAME}" || true
