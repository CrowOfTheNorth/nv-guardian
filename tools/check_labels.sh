#!/usr/bin/bash
# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
# check_labels.sh ROOT: which SELinux label will each file under ROOT get once
# it's installed? Fails on any that isn't a plain one. A program with a special
# label runs with special permissions: a /usr/bin/nvidia... name matched Fedora's
# rule for /usr/bin/nvidia.* and ran as the X server.
# Only reads the policy's rules; SELinux doesn't have to be on (mock).
set -euo pipefail
root=${1:?usage: check_labels.sh ROOT}
rules=${FILE_CONTEXTS:-/etc/selinux/targeted/contexts/files/file_contexts}
plain=" bin_t lib_t usr_t systemd_unit_file_t "
[[ -r $rules ]] || { echo "check_labels: $rules is missing (package selinux-policy-targeted)" >&2; exit 2; }
count=0 bad=0
while IFS= read -r f; do
  path=/${f#"${root%/}"/}
  kind=file; if [[ -L $f ]]; then kind=symlink; fi
  context=$(matchpathcon -n -f "$rules" -m "$kind" "$path")
  type=$(cut -d: -f3 <<<"$context")
  count=$((count + 1))
  if [[ $plain != *" $type "* ]]; then echo "check_labels: $path would get $type" >&2; bad=$((bad + 1)); fi
done < <(find "$root" \( -type f -o -type l \) | sort)
(( count )) || { echo "check_labels: no files in $root" >&2; exit 2; }
echo "check_labels: $count files, $bad with a special label"
(( bad == 0 ))
