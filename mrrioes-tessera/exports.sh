# Umbrel sources this file before rendering Compose. Never source user input.
export TESSERA_MEDIA_BIND=127.0.0.1 TESSERA_MEDIA_PORT= TESSERA_MEDIA_URL=
_tessera_file="${EXPORTS_APP_DATA_DIR}/media-bind.conf"
if [[ -f "${_tessera_file}" ]]; then
  _tessera_input=$(cat "${_tessera_file}")
  if [[ ! "${_tessera_input}" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\ ([0-9]{1,5})$ ]]; then
    echo 'Invalid Tessera media-bind.conf; expected RFC1918 IPv4 and port' >&2; return 1
  fi
  _a=$((10#${BASH_REMATCH[1]})) _b=$((10#${BASH_REMATCH[2]})) _c=$((10#${BASH_REMATCH[3]})) _d=$((10#${BASH_REMATCH[4]})) _port=$((10#${BASH_REMATCH[5]}))
  if (( _a > 255 || _b > 255 || _c > 255 || _d > 255 || _port < 1 || _port > 65535 )) || ! (( _a == 10 || (_a == 172 && _b >= 16 && _b <= 31) || (_a == 192 && _b == 168) )); then
    echo 'Invalid Tessera media-bind.conf; use an RFC1918 IPv4 address and valid port' >&2; return 1
  fi
  export TESSERA_MEDIA_BIND="${_a}.${_b}.${_c}.${_d}" TESSERA_MEDIA_PORT="${_port}"
  export TESSERA_MEDIA_URL="http://${TESSERA_MEDIA_BIND}:${TESSERA_MEDIA_PORT}"
fi
_tessera_tmp=$(mktemp "${EXPORTS_APP_DIR}/.media-runtime.env.XXXXXX")
printf 'SCREEN_CAMERA_URL=%s\n' "${TESSERA_MEDIA_URL}" > "${_tessera_tmp}"
mv -f "${_tessera_tmp}" "${EXPORTS_APP_DIR}/media-runtime.env"
unset _tessera_file _tessera_input _a _b _c _d _port _tessera_tmp
