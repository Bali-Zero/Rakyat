#!/bin/bash
# Passport OCR service runner (Pro). Reads ONLY PASSPORT_OCR_TOKEN and OLLAMA_URL
# from the env file; never echoes values.
set -euo pipefail

REPO_ROOT="${PASSPORT_OCR_REPO_ROOT:-/Users/nuzantara/nuzantara}"
cd "${REPO_ROOT}/apps/backend-rag"
# shellcheck disable=SC1091
source .venv/bin/activate

ENV_FILE="${PASSPORT_OCR_ENV_FILE:-${HOME}/.config/nuzantara/passport-ocr.env}"
if [[ -f "${ENV_FILE}" ]]; then
    for _k in PASSPORT_OCR_TOKEN OLLAMA_URL; do
        _line="$(grep -E "^${_k}=" "${ENV_FILE}" | tail -1 || true)"
        if [[ -n "${_line}" ]]; then
            _value="${_line#*=}"
            if [[ "${_value}" == \"*\" && "${_value}" == *\" ]]; then
                _value="${_value:1:${#_value}-2}"
            elif [[ "${_value}" == \'*\' && "${_value}" == *\' ]]; then
                _value="${_value:1:${#_value}-2}"
            fi
            export "${_k}=${_value}"
        fi
    done
    unset _k _line _value
fi

export PYTHONPATH="$PWD"
exec python -m uvicorn backend.services.passport_scan.pro_ocr:app \
    --host 127.0.0.1 --port "${PASSPORT_OCR_PORT:-18796}" --workers 1 --no-access-log
