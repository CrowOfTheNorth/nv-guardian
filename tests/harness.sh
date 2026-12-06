#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later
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
