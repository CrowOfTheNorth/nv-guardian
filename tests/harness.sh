#!/usr/bin/env bash
# Runs signed-nvidia's main() with test stubs loaded on top.
#   SN_SCRIPT  path to signed-nvidia
#   SN_STUBS   file that overrides paths/functions (optional)
# shellcheck source=/dev/null
source "$SN_SCRIPT"
if [[ -n ${SN_STUBS:-} ]]; then
  # shellcheck source=/dev/null
  source "$SN_STUBS"
fi
main "$@"
