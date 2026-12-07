#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs nv-guardian-cli's main() on a fake machine, with test stubs on top.
#   SN_SCRIPT   path to nv-guardian-cli
#   SN_MACHINE  the fake machine: every system path and uname (always loaded)
#   SN_STUBS    file that overrides paths/functions for one test (optional)
# PATH holds only plain tools (tests/run.sh, REAL_TOOLS); any other command
# the script runs is logged to $SN_T/unexpected-commands and fails, so no
# result depends on the machine or chroot the tests run on.
command_not_found_handle() {
  printf '%s   (stubs: %s; command: %s)\n' "$1" "${SN_STUBS:-none}" "$*" >> "$SN_T/unexpected-commands"
  printf 'test harness: %s is not available here (stub it)\n' "$1" >&2
  return 127
}
# shellcheck source=/dev/null
source "$SN_SCRIPT"
# shellcheck source=/dev/null
source "$SN_MACHINE"
if [[ -n ${SN_STUBS:-} ]]; then
  # shellcheck source=/dev/null
  source "$SN_STUBS"
fi
main "$@"
