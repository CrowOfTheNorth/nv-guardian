#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
# Offline tests for nv-guardian-cli. No root, no network, no changes outside a
# temp dir, and nothing read from the machine they run on: every system path
# points into a fake machine in the temp dir, uname is fixed, and the script
# only finds the plain tools in REAL_TOOLS. Anything else (mokutil, rpm,
# modprobe, systemctl, ...) must be stubbed by the test, or the run fails.
# Needs: bash, coreutils, diffutils, findutils, grep, sed, gawk,
# util-linux-core (flock), jq, openssl, and dnf5 (the tests themselves ask the
# real dnf how it reads a merged dnf.conf). Works as non-root, offline, with any HOME and locale.
# shellcheck disable=SC2016  # the bash -c snippets take their values as $1.. on purpose
set -uo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPT="$HERE/../nv-guardian-cli"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export SN_T="$T"

# The only real programs the script may run in the tests.
REAL_TOOLS=(
  bash sh cat cp mv rm rmdir mkdir ln ls touch chmod chown stat mktemp readlink realpath
  basename dirname head tail sort uniq wc tr cut paste tee comm cmp diff od
  grep sed awk gawk find xargs date sleep env id printf true false seq
  sha256sum shred truncate flock openssl jq sync timeout
)
mkdir -p "$T/realbin" "$T/home" "$T/tmp" "$T/overrides"
for cmd in "${REAL_TOOLS[@]}"; do
  p=$(type -P "$cmd") || { echo "missing $cmd (see Needs: at the top)" >&2; exit 2; }
  ln -s "$p" "$T/realbin/$cmd"
done
command -v dnf >/dev/null || { echo "missing dnf (see Needs: at the top)" >&2; exit 2; }

PASSED=0 FAILED=0
ok()  { PASSED=$((PASSED + 1)); printf 'ok   %s\n' "$1"; }
bad() {
  FAILED=$((FAILED + 1)); printf 'FAIL %s\n' "$1"
  printf '     rc=%s\n     stdout: %s\n     stderr: %s\n' "$RC" "${OUT:0:${SN_SHOW:-400}}" "${ERR:0:${SN_SHOW:-400}}"
}
expect() { local name=$1; shift; if "$@" >/dev/null; then ok "$name"; else bad "$name"; fi; }

# sn <stubs-file|-> <args...>   -> OUT, ERR, RC
sn() {
  local stubs=$1; shift
  [[ $stubs == - ]] && stubs=""
  RC=0
  OUT=$(PATH="$T/realbin" HOME="$T/home" TMPDIR="$T/tmp" LC_ALL=C.UTF-8 LANG=C.UTF-8 \
        SN_SCRIPT="$SCRIPT" SN_MACHINE="$T/machine.sh" SN_STUBS="$stubs" \
        "$T/realbin/bash" "$HERE/harness.sh" "$@" 2>"$T/stderr" <"${SN_STDIN:-/dev/null}") || RC=$?
  ERR=$(cat "$T/stderr")
}
json_ok() { jq -e . >/dev/null 2>&1 <<<"$OUT"; }
jqv() { jq -r "$1" <<<"$OUT"; }

# ---------------------------------------------------------------------------
# The fake machine every run starts from (tests/harness.sh loads it before
# the test's own stubs): every path the script reads or writes is in the
# temp dir, and empty unless a test fills it.
# ---------------------------------------------------------------------------
M="$T/machine"
mkdir -p "$M"
cat > "$T/machine.sh" <<'EOF'
M="$SN_T/machine"
CONF_FILE="$M/nv-guardian.conf"
OS_RELEASE="$M/os-release"
PROC_CMDLINE="$M/cmdline"
TPM_VERSION_FILE="$M/tpm_version_major"
IOMMU_DIR="$M/iommu"
DMAR_TABLE="$M/DMAR"
LOCKDOWN_FILE="$M/lockdown"
LSM_FILE="$M/lsm"
KEXEC_FILE="$M/kexec_load_disabled"
TAINT_FILE="$M/tainted"
SYS_MODULE_DIR="$M/module"
EFI_DIR="$M/efi"
MODULES_DIR="$M/lib-modules"
LIB_DIR="$M/lib64"
FIRMWARE_DIR="$M/firmware"
PROC_DIR="$M/proc"
RUNNING_FILE="$SN_T/running"
AKMODS_CERT="$M/akmods-key.der"
OSTREE_FLAG="$M/ostree-booted"
BOOT_ID_FILE="$M/boot_id"
GUARDIAN_ICON="$M/nv-guardian.png"
STATE_DIR="$SN_T/state"
LOCK_FILE="$SN_T/lock"
DNF_CACHE="$SN_T/dnf-cache"
KEY_DIR="$SN_T/pki"
KEY_PATH="$SN_T/pki/key.der"
HASH_DIR="$SN_T"
REBOOT_FLAG="$SN_T/reboot-required"
DNF_CONF="$SN_T/dnf.conf"
# Every system path the tool may touch points into the temp dir.
OVERRIDE_DIR="$SN_T/overrides"
OLD_TOOL_POLL=0
FP_SYSTEM_DIR="$SN_T/fpsys"
OLD_TOOL_SCRIPT="$SN_T/old/sbin/fortnite-on-linux"
OLD_TOOL_UNIT_DIR="$SN_T/old/units"
OLD_TOOL_DATA="$SN_T/old/fortnite-data"
OLD_FLATPAK_ACTIONS="$SN_T/old/actions.d/nvidia-flatpak-sync.actions"
OLD_FLATPAK_SCRIPT="$SN_T/old/bin/nvidia-flatpak-sync.sh"
OLD_FLATPAK_LOG="$SN_T/old/log/nvidia-flatpak-sync.log"
PROTECT_FILE="$SN_T/protected.d/nv-guardian.conf"
NVIDIA_VERSION_FILE="$SN_T/nvidia_version"
GRUB_DEFAULTS="$SN_T/grub"
KERNEL_CMDLINE="$SN_T/kernel_cmdline"
UNIT_DIR="$SN_T/units"
CACHE_DIR="$SN_T/cache"
BOOT_DIR="$M/boot"
MODPROBE_DIRS=("$M/etc-modprobe.d" "$M/usr-modprobe.d")
AKMODS_CACHE="$M/akmods"
DOWNLOAD_WAITS=(0 0 0 0)
LOOKUP_WAITS=(0 0)
NET_PROBE_URL="https://probe.test"
GUARDIAN_HELPER="$SN_T/libexec/nv-guardian/helper"
GUARDIAN_CHECK_HELPER="$SN_T/libexec/nv-guardian/check-helper"
GUARDIAN_POLICY="$SN_T/polkit/io.github.crowofthenorth.nvguardian.policy"
SELF_PATH="$SN_T/self/nv-guardian-cli"
SELF_DIRS="$SN_T/self"
uname() {
  case ${1:-} in
    -r) echo 7.3.6-300.fc45.x86_64 ;;
    -m) echo x86_64 ;;
    *) echo Linux ;;
  esac
}
EOF

# Common stubs: no root, no system changes.
cat > "$T/common.sh" <<'EOF'
# systemd with none of the units installed (tests that need units stub it).
systemctl() {
  case ${1:-} in
    is-enabled) echo not-found; return 1 ;;
    list-unit-files) return 0 ;;
  esac
  return 0
}
# No Flatpak unless a test provides one.
have_flatpak() { [[ -e $SN_T/have_flatpak ]]; }
need_root() { :; }
is_root() { return 1; }
preflight() { :; }
fedora_release() { echo 45; }
notify_desktop() { :; }
EOF

# ---------------------------------------------------------------------------
echo "# CLI"
sn - --help;              expect "--help exits 0" test "$RC" = 0
sn - nosuchcommand;       expect "unknown command exits 2" test "$RC" = 2
sn - status --bogus;      expect "unknown option exits 2" test "$RC" = 2
sn - update --json;       expect "--json on update exits 2" test "$RC" = 2
sn - status --password-stdin; expect "--password-stdin on status exits 2" test "$RC" = 2
sn - mok-cleanup --password-stdin; expect "mok-cleanup --password-stdin needs --yes" test "$RC" = 2
sn - version;             expect "version prints" grep -q '^nv-guardian-cli [0-9]' <<<"$OUT"

# ---------------------------------------------------------------------------
echo "# TEST_NO_GPU override"
cat > "$T/gpu.sh" <<'EOF'
main() { "$@"; }
lspci() { if [[ -e $SN_T/has_gpu ]]; then echo "01:00.0 VGA compatible controller: NVIDIA"; fi; }
EOF
sn "$T/gpu.sh" need_nvidia_gpu
expect "no GPU: refuses" test "$RC" = 1
expect "no GPU: says why" grep -q "no NVIDIA GPU found" <<<"$ERR"
printf 'TEST_NO_GPU=1\n' > "$T/testgpu.sh"; cat "$T/gpu.sh" >> "$T/testgpu.sh"
sn "$T/testgpu.sh" need_nvidia_gpu
expect "TEST_NO_GPU=1: carries on" test "$RC" = 0
expect "TEST_NO_GPU=1: warns" grep -q "TEST_NO_GPU=1" <<<"$ERR"
touch "$T/has_gpu"; sn "$T/gpu.sh" need_nvidia_gpu
expect "GPU present: passes" test "$RC" = 0 -a -z "$ERR"
rm -f "$T/has_gpu"

# ---------------------------------------------------------------------------
echo "# JSON helpers and key classification"
cat > "$T/eval.sh" <<'EOF'
main() { "$@"; }
EOF
sn "$T/eval.sh" json_str $'quote" back\\ nl\n tab\t ctl\x01 end'
expect "json_str output parses" json_ok
expect "json_str round-trips" test "$(jq -r . <<<"$OUT")" = $'quote" back\\ nl\n tab\t ctl end'

AKMODS_SUBJ="C=US, ST=None, L=None, O=fedora, OU=fedora, CN=fedora_1700000000_0123abcd, emailAddress=akmods@fedora"
FEDORA_SUBJ="C=US, ST=Massachusetts, L=Cambridge, O=Red Hat, Inc., OU=Fedora Secure Boot CA 20200709, CN=fedoraca"
UBLUE_SUBJ="O=Universal Blue, OU=kernel signing, CN=ublue kernel, emailAddress=security@universal-blue.org"
sn "$T/eval.sh" mok_trusted "$FEDORA_SUBJ"; expect "Fedora CA is trusted" test "$RC" = 0
sn "$T/eval.sh" mok_trusted "$UBLUE_SUBJ";  expect "Universal Blue key is trusted" test "$RC" = 0
sn "$T/eval.sh" mok_trusted "$AKMODS_SUBJ"; expect "akmods key named 'fedora' is NOT trusted" test "$RC" = 1
sn "$T/eval.sh" mok_trusted "CN=ublue-pc_123 Signing key"; expect "hostname containing 'ublue' is NOT trusted" test "$RC" = 1

cat > "$T/progress.sh" <<'EOF'
main() { PROGRESS=1; progress 4 8 "Installing the new kernel and driver"; }
EOF
sn "$T/progress.sh"
expect "progress line format" test "$OUT" = "@@PROGRESS 4 8 Installing the new kernel and driver"

# ---------------------------------------------------------------------------
echo "# check-update"
DIG_A="sha256:$(printf 'a%.0s' {1..64})"
DIG_B="sha256:$(printf 'b%.0s' {1..64})"
cat > "$T/cu.sh" <<EOF
source "\$SN_T/common.sh"
remote_digest() { cat "\$SN_T/remote_digest"; }
resolve_image() { echo x >> "\$SN_T/resolve_calls"; cat "\$SN_T/image"; }
installed_kmod_info() { INST_DRIVER=620.85.02 INST_KERNEL=7.3.6-300.fc45.x86_64 INST_SIGNER="ublue kernel"; }
newest_installed_kernel() { echo 7.3.6-300.fc45.x86_64; }
find_kernel() { KERNEL_AVAILABLE=1 KERNEL_SOURCE=koji; }
EOF
set_remote() { printf '%s\n' "$1" > "$T/remote_digest"; }
set_image()  { printf '%s %s\n' "$1" "$2" > "$T/image"; }
resolves()   { [[ -f $T/resolve_calls ]] && wc -l < "$T/resolve_calls" || echo 0; }
AV="$T/state/available.json"

set_remote "$DIG_A"; set_image 7.3.6-300.fc45.x86_64 620.85.02
sn "$T/cu.sh" check-update --json
expect "up to date: exit 0" test "$RC" = 0
expect "up to date: update_available false" test "$(jqv .update_available)" = false
expect "up to date: available.json written" jq -e '.available_driver == "620.85.02"' "$AV"
expect "available.json is world-readable" test "$(stat -c %a "$AV")" = 644
expect "stdout equals available.json" test "$OUT" = "$(cat "$AV")"

set_remote "$DIG_B"; set_image 7.4.2-200.fc45.x86_64 625.10.01
sn "$T/cu.sh" check-update --json
expect "update: exit 10" test "$RC" = 10
expect "update: versions from the image" test "$(jqv '[.available_driver,.available_kernel,.current_driver]|join(" ")')" = "625.10.01 7.4.2-200.fc45.x86_64 620.85.02"
expect "update: held_days 0" test "$(jqv .held_days)" = 0
calls=$(resolves)

sn "$T/cu.sh" check-update --json
expect "same digest: no second pull" test "$(resolves)" = "$calls"
expect "same digest: still exit 10" test "$RC" = 10

sed -i "s/^HELD_SINCE=.*/HELD_SINCE=$(date -Is -d '20 days ago')/" "$T/state/available.state"
sn "$T/cu.sh" check-update --json
expect "held 20 days" test "$(jqv .held_days)" = 20

cat > "$T/cu-offline.sh" <<'EOF'
source "$SN_T/cu.sh"
remote_digest() { echo "Get https://ghcr.io/v2/: dial tcp: lookup ghcr.io: no such host" >&2; return 1; }
EOF
sn "$T/cu-offline.sh" check-update --json
expect "offline: exit 1" test "$RC" = 1
expect "offline: error recorded" grep -q 'no such host' <<<"$(jqv .error)"
expect "offline: last good versions kept" test "$(jqv '.available_driver + " " + (.update_available|tostring)')" = "625.10.01 true"
expect "offline: held_since kept" test "$(jqv .held_days)" = 20
expect "offline: file valid JSON" jq -e '.error != null' "$AV"

cat > "$T/cu-pullfail.sh" <<'EOF'
source "$SN_T/cu.sh"
resolve_image() { echo "error: couldn't download the image" >&2; return 1; }
EOF
rm -f "$T/state/available.state"
set_remote "$DIG_A"
sn "$T/cu-pullfail.sh" check-update --json
expect "pull failure with no history: exit 1" test "$RC" = 1
expect "pull failure: no invented version" test "$(jqv '.available_driver, .update_available' | tr '\n' ' ')" = "null null "

cat > "$T/cu-akmods.sh" <<'EOF'
source "$SN_T/cu.sh"
installed_kmod_info() { INST_DRIVER=620.85.02 INST_KERNEL=7.3.6-300.fc45.x86_64 INST_SIGNER="fedora_1700000000_0123abcd"; }
EOF
rm -f "$T/state/available.state"
set_image 7.4.2-200.fc45.x86_64 625.10.01
sn "$T/cu-akmods.sh" check-update --json
expect "akmods driver installed: no update offered" test "$(jqv .update_available)" = false
expect "akmods driver installed: current_driver null" test "$(jqv .current_driver)" = null
expect "akmods driver installed: note explains" grep -q 'run setup' <<<"$(jqv .note)"

cat > "$T/cu-older.sh" <<'EOF'
source "$SN_T/cu.sh"
installed_kmod_info() { INST_DRIVER=630.00 INST_KERNEL=7.5.0-100.fc45.x86_64 INST_SIGNER="ublue kernel"; }
EOF
rm -f "$T/state/available.state"
sn "$T/cu-older.sh" check-update --json
expect "image kernel older than installed: no update" test "$(jqv .update_available)" = false
expect "image kernel older: note explains" grep -q 'older than the installed driver' <<<"$(jqv .note)"

cat > "$T/cu-newer-fedora.sh" <<'EOF'
source "$SN_T/cu.sh"
newest_installed_kernel() { echo 7.5.0-100.fc45.x86_64; }
EOF
rm -f "$T/state/available.state"
sn "$T/cu-newer-fedora.sh" check-update --json
expect "unused newer Fedora kernel doesn't hide an update" test "$(jqv .update_available)" = true
expect "check-update reports the kernel's source" test "$(jqv '"\(.kernel_available) \(.kernel_source)"')" = "true koji"

cat > "$T/cu-nokernel.sh" <<'EOF'
source "$SN_T/cu.sh"
find_kernel() { KERNEL_AVAILABLE=0 KERNEL_SOURCE=""; }
EOF
sn "$T/cu-nokernel.sh" check-update --json
expect "kernel not obtainable: exit 0, no update offered" test "$RC $(jqv '"\(.update_available) \(.kernel_available)"')" = "0 false false"
expect "kernel not obtainable: note explains" grep -q "isn't available from Fedora" <<<"$(jqv .note)"

rm -f "$T/state/available.state" "$AV"
sn "$T/cu.sh" check-update --dry-run --json
expect "dry run writes nothing" test ! -e "$AV"

# Two checks at once (the daily one and NV Guardian's button).
hold_lock() { # SECONDS: another run holds the lock until then
  rm -f "$T/held"
  ( exec 8>"$T/lock"; flock 8; : > "$T/held"; sleep "$1" ) & HOLDER=$!
  until [[ -e $T/held ]]; do sleep 0.05; done
}
cat > "$T/cu-wait.sh" <<'EOF'
source "$SN_T/cu.sh"
LOCK_WAIT=30
EOF
hold_lock 1
sn "$T/cu-wait.sh" check-update --json
wait "$HOLDER"
expect "overlapping checks: the second waits, then checks" test "$RC" = 10 -a -e "$AV"
expect "overlapping checks: says it's waiting, on stderr only" grep -q 'waiting up to 30 seconds' <<<"$ERR"
expect "overlapping checks: stdout is still one JSON object" test "$(jq -s length <<<"$OUT")" = 1
rm -f "$T/state/available.state" "$AV"; calls=$(resolves)
cat > "$T/cu-busy.sh" <<'EOF'
source "$SN_T/cu.sh"
LOCK_WAIT=0.2
EOF
hold_lock 3
sn "$T/cu-busy.sh" check-update --json
wait "$HOLDER"
expect "other run takes too long: exit 50" test "$RC" = 50
expect "other run takes too long: nothing checked or written" test ! -e "$AV" -a "$(resolves)" = "$calls" -a -z "$OUT"
expect "the daily check treats 50 as fine" grep -qx 'SuccessExitStatus=10 50' "$HERE/../systemd/nv-guardian-check.service"

# ---------------------------------------------------------------------------
echo "# setup --password-stdin"
PW="hunter2-secret"
cat > "$T/setup.sh" <<'EOF'
source "$SN_T/common.sh"
fetch_key() { mkdir -p "$KEY_DIR"; : > "$KEY_PATH"; }
key_enrolled() { return 1; }
key_pending() { [[ -e $SN_T/pending ]]; }
mokutil() {
  case $1 in
    --generate-hash) local p; IFS= read -r p; openssl passwd -6 -stdin <<<"$p" ;;
    --sb-state) echo "SecureBoot enabled" ;;
    *) echo "mokutil $*" >> "$SN_T/mokutil_calls" ;;
  esac
}
EOF
printf '%s\n' "$PW" > "$T/pw"
SN_STDIN="$T/pw" sn "$T/setup.sh" setup --dry-run --password-stdin
expect "setup dry-run: exit 0" test "$RC" = 0
expect "setup dry-run: would import with a hash file" grep -q -- '\[dry-run\] mokutil --import .* --hash-file ' <<<"$OUT"
expect "setup: password never printed" bash -c '! grep -qF "$1" <<<"$2$3"' _ "$PW" "$OUT" "$ERR"
expect "setup: hash file wiped" bash -c '! ls "$1"/nv-guardian-hash.* >/dev/null 2>&1' _ "$T"

SN_STDIN="$T/pw" sn "$T/setup.sh" setup --password-stdin
expect "setup: exit 20 (reboot to enroll)" test "$RC" = 20
expect "setup: mokutil --import got --hash-file" grep -q -- '--import .* --hash-file ' "$T/mokutil_calls"
expect "setup: password not on mokutil's command line" bash -c '! grep -qF "$1" "$2"' _ "$PW" "$T/mokutil_calls"

: > "$T/pending"; : > "$T/mokutil_calls"
SN_STDIN="$T/pw" sn "$T/setup.sh" setup --password-stdin
expect "setup redo: revokes old request first" test "$(head -n1 "$T/mokutil_calls")" = "mokutil --revoke-import"
rm -f "$T/pending"

printf 'short\n' > "$T/shortpw"
SN_STDIN="$T/shortpw" sn "$T/setup.sh" setup --password-stdin
expect "setup: short password rejected" test "$RC" = 1
SN_STDIN=/dev/null sn "$T/setup.sh" setup --password-stdin
expect "setup: empty stdin rejected" test "$RC" = 1

# ---------------------------------------------------------------------------
echo "# mok-cleanup"
mkdir -p "$T/moks"
mkcert() {
  openssl req -x509 -newkey rsa:2048 -nodes -keyout /dev/null -days 1 \
    -subj "$2" -outform der -out "$T/moks/$1" >/dev/null 2>&1
}
mkcert MOK-0001.der "/C=US/ST=Massachusetts/L=Cambridge/O=Red Hat, Inc./OU=Fedora Secure Boot CA 20200709/CN=fedoraca"
mkcert MOK-0002.der "/O=Universal Blue/OU=kernel signing/CN=ublue kernel/emailAddress=security@universal-blue.org"
mkcert MOK-0003.der "/C=US/ST=None/L=None/O=fedora/OU=fedora/CN=fedora_1700000000_0123abcd/emailAddress=akmods@fedora"
cat > "$T/mok.sh" <<'EOF'
source "$SN_T/setup.sh"
have_efi() { return 0; }
export_moks() { cp "$SN_T"/moks/*.der "$1"/; }
rpm() { return 0; }   # no akmod packages
EOF
sn "$T/mok.sh" mok-cleanup --json
expect "mok-cleanup --json: valid" json_ok
expect "mok-cleanup --json: only the akmods key" test "$(jqv '[.delete[].subject] | length')" = 1
expect "mok-cleanup --json: akmods key listed" grep -q 'akmods@fedora' <<<"$(jqv '.delete[0].subject')"
expect "mok-cleanup --json: Fedora + ublue kept" test "$(jqv '[.keep[].subject] | length')" = 2
expect "mok-cleanup --json: exit 30" test "$RC" = 30

: > "$T/mokutil_calls"
SN_STDIN="$T/pw" sn "$T/mok.sh" mok-cleanup --password-stdin --yes
expect "mok-cleanup: exit 20" test "$RC" = 20
expect "mok-cleanup: deletes exactly one key" test "$(grep -c -- '--delete' "$T/mokutil_calls")" = 1
expect "mok-cleanup: deletes MOK-0003 with a hash file" grep -q -- '--delete .*MOK-0003.der --hash-file ' "$T/mokutil_calls"
expect "mok-cleanup: never deletes Fedora/ublue" bash -c '! grep -qE "MOK-000[12]" "$1"' _ "$T/mokutil_calls"
expect "mok-cleanup: password never printed" bash -c '! grep -qF "$1" <<<"$2$3"' _ "$PW" "$OUT" "$ERR"

# Something still needs the key: never queue its removal.
key_serial() { openssl x509 -inform der -noout -serial -in "$T/moks/MOK-0003.der" | sed 's/serial=//; s/../&:/g; s/:$//'; }
mok_refused() {  # NAME WHO
  : > "$T/mokutil_calls"
  SN_STDIN="$T/pw" sn "$T/mok-used.sh" mok-cleanup --password-stdin --yes --progress
  expect "mok-cleanup, $1: exit 49" test "$RC" = 49
  expect "mok-cleanup, $1: names it" grep -qxF "@@LEFT $2" <<<"$OUT"
  expect "mok-cleanup, $1: no request made or withdrawn" bash -c '! grep -qE -- "--(delete|revoke-delete|import)" "$1"' _ "$T/mokutil_calls"
  expect "mok-cleanup, $1: password never printed" bash -c '! grep -qF "$1" <<<"$2$3"' _ "$PW" "$OUT" "$ERR"
}
mok_used() { { echo 'source "$SN_T/mok.sh"'; cat; } > "$T/mok-used.sh"; rm -rf "$T/mu"; mkdir -p "$T/mu/mod/7.3.6-300.fc45.x86_64/extra/x" "$T/mu/boot"; }
mok_used <<'EOF'
rpm() { case "$*" in *"akmod-*"*) echo akmod-nvidia ;; *) return 1 ;; esac; }
EOF
mok_refused "RPM Fusion's driver, no module built yet" "RPM Fusion's NVIDIA driver"
expect "mok-cleanup: says why in plain words" grep -q "only loads drivers signed with a key this computer trusts" <<<"$OUT$ERR"
sn "$T/mok-used.sh" mok-cleanup --json
expect "mok-cleanup --json: needed_by" test "$RC:$(jqv '.delete[0].needed_by[0]')" = "30:RPM Fusion's NVIDIA driver"

for how in serial name; do
  mok_used <<EOF
MODULES_DIR="\$SN_T/mu/mod"
rpm() { case "\$*" in "-qf "*) echo kmod-v4l2loopback-7.3.6-300.fc45.x86_64 ;; *) return 0 ;; esac; }
modinfo() { case "$how:\$2" in serial:sig_key) echo "$(key_serial)" ;; name:signer) echo fedora_1700000000_0123abcd ;; *) echo other ;; esac; }
EOF
  touch "$T/mu/mod/7.3.6-300.fc45.x86_64/extra/x/v4l2loopback.ko.xz"
  mok_refused "a module signed with it ($how)" "v4l2loopback"
done

mok_used <<'EOF'
BOOT_DIR="$SN_T/mu/boot"
rpm() { case "$*" in "-qf "*) return 1 ;; *) return 0 ;; esac; }
EOF
{ head -c 200000 /dev/zero; cat "$T/moks/MOK-0003.der"; head -c 300 /dev/zero; } > "$T/mu/boot/vmlinuz-7.3.6-custom"
mok_refused "a kernel signed with it" "$T/mu/boot/vmlinuz-7.3.6-custom"

mok_used <<'EOF'
MODULES_DIR="$SN_T/mu/mod" BOOT_DIR="$SN_T/mu/boot"
modinfo() { case $2 in sig_key) echo 7D:F8:7A:F5:DE:E7:38:D9:FA:C2 ;; signer) echo "ublue kernel" ;; esac; }
EOF
touch "$T/mu/mod/7.3.6-300.fc45.x86_64/extra/x/nvidia.ko.xz"
{ head -c 200000 /dev/zero; cat "$T/moks/MOK-0001.der"; } > "$T/mu/boot/vmlinuz-7.3.6-300.fc45.x86_64"
SN_STDIN="$T/pw" sn "$T/mok-used.sh" mok-cleanup --password-stdin --yes
expect "mok-cleanup: the signed driver and Fedora's kernel don't need it" test "$RC" = 20

mok_used <<'EOF'
rpm() { return 1; }
EOF
: > "$T/mokutil_calls"
SN_STDIN="$T/pw" sn "$T/mok-used.sh" mok-cleanup --password-stdin --yes
expect "mok-cleanup: can't check, so it refuses" test "$RC:$(grep -c -- --delete "$T/mokutil_calls")" = "1:0"

rm "$T/moks/MOK-0003.der"
sn "$T/mok.sh" mok-cleanup --json
expect "mok-cleanup clean system: exit 0, nothing to delete" test "$RC:$(jqv '.delete|length')" = "0:0"

# ---------------------------------------------------------------------------
echo "# kargs"
FULL="BOOT_IMAGE=(hd4,gpt2)/vmlinuz-7.3.6 root=UUID=x ro rhgb quiet lockdown=integrity iommu.passthrough=0 intel_iommu=on sysctl.kernel.kexec_load_disabled=1"
cat > "$T/kargs.sh" <<'EOF'
source "$SN_T/common.sh"
read_cmdline() { cat "$SN_T/cmdline"; }
grubby_entries() { cat "$SN_T/entries"; }
grubby() { echo "grubby $*" >> "$SN_T/grubby_calls"; }
EOF
cat > "$T/kargs-root.sh" <<'EOF'
source "$SN_T/kargs.sh"
is_root() { return 0; }
EOF
printf '%s\n' "$FULL" > "$T/cmdline"
sn "$T/kargs.sh" kargs --json
expect "kargs all present: exit 0" test "$RC" = 0
expect "kargs: valid JSON, kernels null without root" test "$(jqv '.kernels')" = null

printf '%s\n' "${FULL/lockdown=integrity/lockdown=confidentiality}" > "$T/cmdline"
sn "$T/kargs.sh" kargs --json
expect "lockdown=confidentiality satisfies lockdown=integrity" test "$(jqv '.running_missing|length')" = 0

printf 'ro quiet lockdown=integrity\n' > "$T/cmdline"
sn "$T/kargs.sh" kargs --json
expect "kargs missing (no root): exit 30" test "$RC" = 30
expect "kargs missing: lists the three missing" test "$(jqv '.running_missing|join(",")')" = "sysctl.kernel.kexec_load_disabled=1,iommu.passthrough=0,intel_iommu=on"

printf '/boot/vmlinuz-7.3.6\t%s\n/boot/vmlinuz-7.2.0\tro quiet\n' "$FULL" > "$T/entries"
sn "$T/kargs-root.sh" kargs --json
expect "kargs root: one entry missing args, exit 30" test "$RC:$(jqv '.boot_entries_ok')" = "30:false"
: > "$T/grubby_calls"
sn "$T/kargs-root.sh" kargs --apply --json
expect "kargs --apply: grubby on ALL kernels" grep -q -- '--update-kernel=ALL --args=lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0 intel_iommu=on' "$T/grubby_calls"
expect "kargs --apply: applied true" test "$(jqv .applied)" = true

printf '/boot/vmlinuz-7.3.6\t%s\n' "$FULL" > "$T/entries"
sn "$T/kargs-root.sh" kargs --json
expect "entries ok but running kernel missing: exit 20 (reboot)" test "$RC:$(jqv .reboot_required)" = "20:true"

rm -rf "${T:?}/state"
sn "$T/kargs-root.sh" kargs --apply
expect "kargs --apply, entries fine already: exit 20, and the request is recorded" test "$RC" = 20 -a -n "$(grep '^KARGS=' "$T/state/requests")"

# A session umask of 027 (login.defs) must not hide the state from the app.
expect "state files are readable whatever the session's umask" eval '
  rm -rf "${T:?}/state"; (umask 027; sn "$T/kargs-root.sh" kargs --apply)
  [[ $(stat -c %a "$T/state" "$T/state/requests" | paste -sd" ") == "755 644" ]]'
mkdir -p "$T/m/nv-guardian"; echo x > "$T/m/nv-guardian/state"; mkdir "$T/m/nv-guardian/undo"
chmod 0750 "$T/m/nv-guardian"; chmod 0640 "$T/m/nv-guardian/state"; chmod 0700 "$T/m/nv-guardian/undo"
printf 'source "$SN_T/common.sh"\nSTATE_DIR="$SN_T/m/nv-guardian"\nis_root() { return 0; }\nmain() { fix_state_modes; }\n' > "$T/modes.sh"
sn "$T/modes.sh"
expect "older installs: folder and files made readable, private folders stay private" test "$(stat -c %a "$T/m/nv-guardian" "$T/m/nv-guardian/state" "$T/m/nv-guardian/undo" | paste -sd' ')" = "755 644 700"

# The record decides what uninstalling removes: what was on every entry before stays.
ALL4="lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0 intel_iommu=on"
kargs_round() {  # ARGS-BEFORE: Setup adds the arguments, then purge runs. Prints what was recorded
  rm -rf "${T:?}/state"; mkdir -p "$T/state"; printf '%s\n' "$1" > "$T/cmdline"
  printf '/boot/vmlinuz-7.3.6\t%s\n/boot/vmlinuz-0-rescue\t%s\n' "$1" "${2:-$1}" > "$T/entries"
  sn "$T/kargs-root.sh" kargs --apply; paste -sd' ' "$T/state/kargs-added"
}
expect "kargs: none there before, so all four are recorded" test "$(kargs_round "ro quiet")" = "$ALL4"
expect "kargs: intel_iommu=on was there before, so it isn't recorded" test "$(kargs_round "ro intel_iommu=on quiet")" = "${ALL4% intel_iommu=on}"
kargs_round "ro intel_iommu=on quiet" >/dev/null
expect "... and the output says that it stays" grep -q "already there, so uninstalling keeps it: intel_iommu=on" <<<"$OUT"
expect "kargs: intel_iommu=on only on some entries: recorded" test "$(kargs_round "ro intel_iommu=on" "ro")" = "$ALL4"
kargs_round "ro quiet" >/dev/null; printf 'ro %s\n' "$ALL4" > "$T/cmdline"
printf '/boot/vmlinuz-7.3.6\tro %s\n/boot/vmlinuz-7.3.7\tro\n' "$ALL4" > "$T/entries"; sn "$T/kargs-root.sh" kargs --apply
expect "kargs --apply again: ours stay recorded, none called the user's" eval '[[ $(paste -sd" " "$T/state/kargs-added") == "$ALL4" && $OUT != *"already there"* ]]'
rm -rf "${T:?}/state"

# Is RPM Fusion's non-free repo on? (status --json)
cat > "$T/rfon.sh" <<'EOF'
dnf() { [[ ! -e $SN_T/dnf-broken ]] || return 1; echo "repo id  repo name"; cat "$SN_T/repos-on"; }
main() { rf_enabled_json; }
EOF
rf_on() { printf '%s\n' "$@" > "$T/repos-on"; sn "$T/rfon.sh"; echo "$OUT"; }
expect "RPM Fusion non-free on" test "$(rf_on "fedora  Fedora" "rpmfusion-nonfree  RPM Fusion")" = true
expect "Fedora's own copy of its NVIDIA repo counts too" test "$(rf_on "rpmfusion-nonfree-nvidia-driver  x" "rpmfusion-nonfree-steam  x")" = true
expect "only free or Steam: off" test "$(rf_on "rpmfusion-free  x" "rpmfusion-nonfree-steam  x")" = false
expect "no RPM Fusion: off" test "$(rf_on "fedora  Fedora")" = false
: > "$T/dnf-broken"; expect "dnf can't say: unknown" test "$(rf_on x)" = null; rm -f "${T:?}/dnf-broken"

# ---------------------------------------------------------------------------
echo "# competing GPU drivers (gpu_blacklist)"
# Only the gpu_blacklist item is asserted; the rest of the check is covered
# under "check on a fake machine" below. modprobe is a fake that prints
# $SN_T/modprobe_c; loaded modules are folders in the fake /sys/module.
cat > "$T/bl.sh" <<'EOF'
modprobe() { [[ ${1:-} == -c ]] && cat "$SN_T/modprobe_c"; }
EOF
gpu_check() { jq -r '.checks[] | select(.id=="gpu_blacklist") | .status' <<<"$OUT"; }
printf 'blacklist nouveau\nblacklist nova_core\noptions nvidia NVreg_EnableS0ixPowerManagement=1\n' > "$T/modprobe_c"
rm -rf "$M/module"
sn "$T/bl.sh" check --json
expect "both blacklisted, none loaded: pass" test "$(gpu_check)" = pass
printf 'blacklist nouveau\n' > "$T/modprobe_c"
sn "$T/bl.sh" check --json
expect "nova_core not blacklisted: warn" test "$(gpu_check)" = warn
mkdir -p "$M/module/nouveau"
sn "$T/bl.sh" check --json
expect "nouveau loaded: fail" test "$(gpu_check)" = fail
rm -rf "$M/module"
sn - check --json
expect "no modprobe: warn (can't read the configuration)" test "$(gpu_check)" = warn
expect "no modprobe: says so" grep -q 'modprobe not available' <<<"$(jqv '.checks[]|select(.id=="gpu_blacklist")|.message')"

# ---------------------------------------------------------------------------
echo "# --json stdout stays clean even if something prints stray output"
cat > "$T/noisy.sh" <<'EOF'
source "$SN_T/cu.sh"
installed_kmod_info() { echo; echo "stray tool output"; INST_DRIVER=620.85.02 INST_KERNEL=7.3.6-300.fc45.x86_64 INST_SIGNER="ublue kernel"; }
EOF
rm -f "$T/state/available.state"; set_remote "$DIG_A"; set_image 7.3.6-300.fc45.x86_64 620.85.02
sn "$T/noisy.sh" check-update --json
expect "check-update --json: stdout starts with '{'" test "${OUT:0:1}" = "{"
expect "check-update --json: stdout is exactly one JSON object" test "$(jq -s length <<<"$OUT")" = 1
expect "check-update --json: stray output went to stderr" grep -q 'stray tool output' <<<"$ERR"
cat > "$T/noisy-status.sh" <<'EOF'
source "$SN_T/common.sh"
installed_kmod_info() { echo; echo "stray"; INST_DRIVER="" INST_KERNEL="" INST_SIGNER=""; }
EOF
sn "$T/noisy-status.sh" status --json
expect "status --json: stdout starts with '{'" test "${OUT:0:1}" = "{"

# ---------------------------------------------------------------------------
echo "# boot-scoped requests (missed MOK screen / pending reboot detection)"
echo "boot-A" > "$T/boot_id"
cat > "$T/req.sh" <<'EOF'
source "$SN_T/common.sh"
BOOT_ID_FILE="$SN_T/boot_id"
EOF
rm -f "$T/state/requests"
sn "$T/req.sh" status --json
expect "status --json: boot_id reported" test "$(jqv .boot_id)" = boot-A
expect "status --json: test_no_gpu false by default" test "$(jqv .test_no_gpu)" = false
expect "status --json: no requests yet" test "$(jqv '.requested_in_boot.enroll')" = null
cat > "$T/req-setup.sh" <<'EOF'
source "$SN_T/setup.sh"
BOOT_ID_FILE="$SN_T/boot_id"
EOF
SN_STDIN="$T/pw" sn "$T/req-setup.sh" setup --password-stdin
expect "setup records the boot that queued enrollment" grep -qx 'ENROLL=boot-A' "$T/state/requests"
cat > "$T/req-mok.sh" <<'EOF'
source "$SN_T/mok.sh"
BOOT_ID_FILE="$SN_T/boot_id"
EOF
echo "boot-B" > "$T/boot_id"
mkcert MOK-0003.der "/C=US/ST=None/L=None/O=fedora/OU=fedora/CN=fedora_1700000000_0123abcd/emailAddress=akmods@fedora"
SN_STDIN="$T/pw" sn "$T/req-mok.sh" mok-cleanup --password-stdin --yes
expect "mok-cleanup records the boot that queued deletion" grep -qx 'DELETE=boot-B' "$T/state/requests"
expect "mok-cleanup keeps the enrollment record" grep -qx 'ENROLL=boot-A' "$T/state/requests"
sn "$T/req.sh" status --json
expect "status --json: enroll request boot" test "$(jqv '.requested_in_boot.enroll')" = boot-A
expect "status --json: no updates request, no old tools' files" test "$(jqv '.requested_in_boot.updates'),$(jqv '.old_tool_files | map(length) | add')" = null,0
expect "status --json: delete request boot" test "$(jqv '.requested_in_boot.delete')" = boot-B
expect "requests file is world-readable" test "$(stat -c %a "$T/state/requests")" = 644
echo "boot-C" > "$T/boot_id"
before=$(cat "$T/state/requests")
SN_STDIN="$T/pw" sn "$T/req-setup.sh" setup --dry-run --password-stdin
expect "dry runs never record requests" test "$(cat "$T/state/requests")" = "$before"

# ---------------------------------------------------------------------------
echo "# adopt"
cat > "$T/adopt.sh" <<'EOF'
source "$SN_T/common.sh"
installed_kmod_info() { echo "look at the driver" >> "$SN_T/systemctl_calls"; INST_DRIVER=620.85.02 INST_KERNEL=7.3.6-300.fc45.x86_64 INST_SIGNER="${SN_INST_SIGNER-ublue kernel}"; }
module_signer() { echo "${SN_RUN_SIGNER-ublue kernel}"; }
collect_mok_facts() { UB_ENROLLED=${SN_UB_ENROLLED-1}; }
unit_state() { if [[ $1 == "$CHECK_TIMER" ]]; then cat "$SN_T/timer_state"; else echo enabled; fi; }
systemctl() {
  echo "systemctl $*" >> "$SN_T/systemctl_calls"
  case $1 in
    show)  # fortnite-on-linux's update runs for as many looks as old_running says
      local n; n=$(cat "$SN_T/old_running" 2>/dev/null || echo 0)
      if (( n > 0 )); then echo $((n - 1)) > "$SN_T/old_running"; echo activating; else echo inactive; fi
      return 0 ;;
    list-unit-files)
      if [[ $2 == fortnite-on-linux-update.timer && -e $SN_T/old_timer ]]; then echo "$2 enabled"; fi
      if [[ $2 == nvidia-flatpak-sync.service && -e $SN_T/old_fsvc ]]; then echo "$2 enabled"; fi
      return 0 ;;
    is-enabled)
      [[ $* == *nvidia-flatpak-sync.service* ]] && { [[ -e $SN_T/old_fsvc_on ]]; return; }
      return 0 ;;
  esac
  return 0
}
EOF
adopt_reset() {
  rm -rf "${T:?}/state" "${T:?}/systemctl_calls" "${T:?}/overrides/80-fortnite-on-linux.repo" "${T:?}/old_timer"
  printf '[main]\ngpgcheck=True\n' > "$T/dnf.conf"
  echo "${1:-disabled}" > "$T/timer_state"
}
calls() { cat "$T/systemctl_calls" 2>/dev/null || true; }

adopt_reset disabled; echo "[x]" > "$T/overrides/80-fortnite-on-linux.repo"; touch "$T/old_timer"
sn "$T/adopt.sh" adopt
expect "adopt (fortnite-on-linux): exit 0" test "$RC" = 0
expect "adopt: fortnite timer disabled" grep -q 'disable --now fortnite-on-linux-update.timer' <<<"$(calls)"
expect "adopt: fortnite override moved aside" test ! -e "$T/overrides/80-fortnite-on-linux.repo" -a -e "$T/state/80-fortnite-on-linux.repo.bak"
expect "adopt: packages held in dnf.conf" grep -q 'managed block' "$T/dnf.conf"
expect "adopt: state records the installed kernel" grep -qx 'KVER=7.3.6-300.fc45.x86_64' "$T/state/state"
expect "adopt: state records the installed driver" grep -qx 'DRIVER_VER=620.85.02' "$T/state/state"
expect "adopt: daily check turned on" grep -q 'enable --now nv-guardian-check.timer' <<<"$(calls)"

# Its override under another name: found by what's in it. Others stay.
adopt_reset disabled; mkdir -p "$T/overrides"
printf '# Written by /usr/local/sbin/fortnite-on-linux, removed by its --restore.\n[fedora]\nexcludepkgs=kernel\n' > "$T/overrides/50-kernels.repo"
printf '[fedora]\nexcludepkgs=kernel\n' > "$T/overrides/10-mine.repo"
sn "$T/adopt.sh" adopt
expect "adopt: renamed fortnite override found by its content" test "$RC" = 0 -a ! -e "$T/overrides/50-kernels.repo" -a -e "$T/state/50-kernels.repo.bak"
expect "adopt: the user's own override stays" test -e "$T/overrides/10-mine.repo" -a ! -e "$T/state/10-mine.repo.bak"
rm -f "$T/overrides/10-mine.repo"

# Its update is running: adopt waits for it, then looks at the driver.
adopt_reset disabled; touch "$T/old_timer"; echo 3 > "$T/old_running"
sn "$T/adopt.sh" adopt
expect "adopt: waits for fortnite-on-linux's running update" test "$RC" = 0 -a "$(cat "$T/old_running")" = 0
expect "adopt: timer off, then the wait, then the driver" bash -c '
  o=$(grep -nE "disable --now fortnite|systemctl show|look at the driver" <<<"$1" | sed -E "s/^[0-9]+://" | uniq | head -n3 | cut -c1-16 | paste -sd,)
  [[ $o == "systemctl disabl,systemctl show -,look at the driv" ]]' _ "$(calls)"
expect "adopt: never stops the running update" bash -c '! grep -q "stop fortnite" <<<"$1"' _ "$(calls)"
printf 'OLD_TOOL_WAIT=10\nOLD_TOOL_POLL=5\nsource "$SN_T/adopt.sh"\nsleep() { :; }\n' > "$T/adopt-wait.sh"
adopt_reset disabled; touch "$T/old_timer"; echo 99 > "$T/old_running"
sn "$T/adopt-wait.sh" adopt
expect "adopt: that update takes too long: exit 50, nothing adopted, its timer back on" test "$RC" = 50 -a ! -e "$T/state/state" -a -n "$(calls | grep 'enable --now fortnite')"
rm -f "$T/old_running"
# Setup's first step as root turns the timer off, long before adopt.
adopt_reset disabled; touch "$T/old_timer"
printf 'source "$SN_T/adopt.sh"\nis_root() { return 0; }\nread_cmdline() { echo ro; }\ngrubby_entries() { printf "/boot/vmlinuz-1\\tro\\n"; }\ngrubby() { echo "grubby" >> "$SN_T/systemctl_calls"; }\nfix_state_modes() { :; }\n' > "$T/kargs-old.sh"
sn "$T/kargs-old.sh" kargs --apply
expect "kargs --apply: fortnite timer off before the first change" bash -c 'grep -m1 -E "disable --now fortnite|^grubby" <<<"$1" | grep -q fortnite' _ "$(calls)"
sn "$T/kargs-old.sh" kargs; rm -f "$T/systemctl_calls"; sn "$T/kargs-old.sh" kargs
expect "kargs without --apply: touches nothing" bash -c '! grep -q "disable" <<<"$1"' _ "$(calls)"

adopt_reset enabled
sn "$T/adopt.sh" adopt --no-timer
expect "adopt --no-timer: exit 0" test "$RC" = 0
expect "adopt --no-timer: daily check turned off" grep -q 'disable --now nv-guardian-check.timer' <<<"$(calls)"
expect "adopt --no-timer: never enables it" bash -c '! grep -q "enable --now nv-guardian-check" <<<"$1"' _ "$(calls)"

adopt_reset "not installed"
sn "$T/adopt.sh" adopt
expect "adopt without timer unit: still exit 0" test "$RC" = 0
expect "adopt without timer unit: says so" grep -q 'not installed' <<<"$ERR"
expect "adopt without timer unit: no enable call" bash -c '! grep -q "enable" <<<"$1"' _ "$(calls)"

adopt_reset; mkdir -p "$T/state"
printf 'IMG_DIGEST=sha256:keep\nKVER=7.3.6-300.fc45.x86_64\nDRIVER_VER=620.85.02\nUPDATED=x\n' > "$T/state/state"
sn "$T/adopt.sh" adopt
expect "adopt: keeps the digest when it matches what is installed" grep -qx 'IMG_DIGEST=sha256:keep' "$T/state/state"
printf 'IMG_DIGEST=sha256:old\nKVER=7.1.0-100.fc45.x86_64\nDRIVER_VER=610.0.0\nUPDATED=x\n' > "$T/state/state"
sn "$T/adopt.sh" adopt
expect "adopt: drops a digest for a different install" grep -qx 'IMG_DIGEST=' "$T/state/state"

adopt_reset
SN_INST_SIGNER="fedora_123" sn "$T/adopt.sh" adopt
expect "adopt refuses a non-Universal Blue install" test "$RC" = 1 -a ! -e "$T/state/state"
adopt_reset
SN_RUN_SIGNER="" sn "$T/adopt.sh" adopt
expect "adopt refuses when the running module isn't Universal Blue" test "$RC" = 1 -a ! -e "$T/state/state"
adopt_reset
SN_UB_ENROLLED=0 sn "$T/adopt.sh" adopt
expect "adopt refuses without the Universal Blue key" test "$RC" = 1 -a ! -e "$T/state/state"
expect "adopt refusal leaves dnf.conf alone" bash -c '! grep -q "managed block" "$1"' _ "$T/dnf.conf"
# A test machine: the module is on disk for this kernel, but nothing is loaded.
adopt_reset disabled; rm -f "$T/nvidia_version"
printf 'TEST_NO_GPU=1\n' > "$T/adopt-nogpu.sh"; cat "$T/adopt.sh" >> "$T/adopt-nogpu.sh"
printf 'nvidia_gpu_present() { return 1; }\n' >> "$T/adopt-nogpu.sh"
sn "$T/adopt-nogpu.sh" adopt
expect "adopt without a card (TEST_NO_GPU): exit 0" test "$RC" = 0
expect "adopt without a card (TEST_NO_GPU): daily check turned on" grep -q 'enable --now nv-guardian-check.timer' <<<"$(calls)"
sn - status --no-timer
expect "--no-timer is only for adopt" test "$RC" = 2

# ---------------------------------------------------------------------------
echo "# dnf.conf: merge the user's own excludes, restore them byte for byte"
cat > "$T/excl.sh" <<'EOF'
source "$SN_T/common.sh"
# Run one internal function instead of a command: sn excl.sh write_excludes
main() { "$@"; }
EOF
excl_case() {  # excl_case NAME CONTENT (backslash escapes like \n expanded; nothing added)
  rm -rf "${T:?}/state"
  printf '%b' "$2" > "$T/dnf.conf"
  cp "$T/dnf.conf" "$T/dnf.orig"
}
merged_line() { grep -E '^excludepkgs=' "$T/dnf.conf" | sed 's/^excludepkgs=//'; }
dnf_effective() {  # what the real dnf makes of $T/dnf.conf: empty install root, only this
  # config file (use_host_config is off with --installroot), no root, no network
  local root; root=$(mktemp -d "$T/root.XXXX")
  HOME="$T/home" dnf --installroot="$root" --config="$T/dnf.conf" --setopt=use_host_config=0 \
    --dump-main-config 2>/dev/null | sed -n 's/^excludepkgs = //p'
}

# 1. No exclude line at all.
excl_case none '[main]\ngpgcheck=True\n'
sn "$T/excl.sh" write_excludes
expect "no exclude line: block added" test "$RC" = 0 -a "$(merged_line | cut -c1-7)" = "kernel "
sn "$T/excl.sh" remove_excludes
expect "no exclude line: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"
expect "restore says dnf.conf changed" grep -q "changed: .*dnf.conf (the hold on kernel and NVIDIA packages is removed)" <<<"$OUT$ERR"
expect "no exclude line: restore leaves no exclude line" bash -c '! grep -Eq "exclude" "$1"' _ "$T/dnf.conf"
expect "no exclude line: state cleaned up" test ! -e "$T/state/dnf-excludes"

# 2. exclude=cockpit* (a user's own exclude).
excl_case cockpit '# see `man dnf.conf`\n\n[main]\nexclude=cockpit*\n'
sn "$T/excl.sh" write_excludes
expect "exclude=cockpit*: merge succeeds" test "$RC" = 0
expect "exclude=cockpit*: user entry first, then ours" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=cockpit* kernel kernel-core "* ]]' _ "$T/dnf.conf"
expect "exclude=cockpit*: no second exclude line" test "$(grep -Ec '^[[:space:]]*(exclude|excludepkgs)[[:space:]]*=' "$T/dnf.conf")" = 1
expect "exclude=cockpit*: original line saved verbatim" test "$(cat "$T/state/dnf-excludes/1")" = 'exclude=cockpit*'
expect "exclude=cockpit*: dnf applies cockpit* and the hold" bash -c '[[ ,$1, == *,cockpit\*,* && ,$1, == *,kmod-nvidia\*,* ]]' _ "$(dnf_effective)"
cp "$T/dnf.conf" "$T/dnf.once"
sn "$T/excl.sh" write_excludes
expect "rerun is idempotent (file unchanged)" cmp -s "$T/dnf.conf" "$T/dnf.once"
expect "rerun adds no duplicate entries" test "$(merged_line | tr ' ' '\n' | grep -cx 'kernel-core')" = 1
sn "$T/excl.sh" remove_excludes
expect "exclude=cockpit*: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# 3. excludepkgs= with commas and spaces.
excl_case commas '[main]\ngpgcheck=True\nexcludepkgs=foo,bar* , baz\ninstallonly_limit=3\n'
sn "$T/excl.sh" write_excludes
expect "commas: user entries kept in order" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=foo bar* baz kernel "* ]]' _ "$T/dnf.conf"
expect "commas: block sits where the user's line was" test "$(sed -n 3p "$T/dnf.conf" | cut -c1-5)" = "# >>>"
sn "$T/excl.sh" remove_excludes
expect "commas: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# 4. Several lines, one with a continuation, plus an exclude in another section.
excl_case multi '[main]\nexclude=a\ngpgcheck=1\nexcludepkgs=b c\n  d\nbest=False\n\n[updates-testing]\nexclude=notmain\n'
sn "$T/excl.sh" write_excludes
expect "several lines: all user entries merged, in order" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=a b c d kernel "* ]]' _ "$T/dnf.conf"
expect "several lines: later line replaced by a placeholder" grep -q 'an exclude line from here was merged' "$T/dnf.conf"
expect "several lines: other sections untouched" grep -qx 'exclude=notmain' "$T/dnf.conf"
expect "several lines: continuation saved with its line" test "$(cat "$T/state/dnf-excludes/2")" = $'excludepkgs=b c\n  d'
expect "several lines: dnf sees a,b,c,d and the hold" bash -c '[[ ,$1, == *,a,b,c,d,kernel,* ]]' _ "$(dnf_effective)"
sn "$T/excl.sh" remove_excludes
expect "several lines: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# 5. An existing managed block from an earlier version (no saved state).
excl_case oldblock '[main]\n# >>> nv-guardian managed block (do not edit) >>>\nexcludepkgs=kernel kernel-core\n# <<< nv-guardian managed block <<<\ngpgcheck=True\n'
sn "$T/excl.sh" write_excludes
expect "old block: rewritten in place, full list" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=kernel kernel-core kernel-modules "* ]]' _ "$T/dnf.conf"
expect "old block: still one block" test "$(grep -c 'managed block (do not edit)' "$T/dnf.conf")" = 1
sn "$T/excl.sh" remove_excludes
expect "old block: restore leaves no exclude line" test "$(cat "$T/dnf.conf")" = $'[main]\ngpgcheck=True'

# 6. The user edits their entries on our line later: kept on rewrite.
excl_case edited '[main]\nexclude=cockpit*\n'
sn "$T/excl.sh" write_excludes
sed -i 's/^excludepkgs=cockpit\* /excludepkgs=cockpit* myapp* /' "$T/dnf.conf"
sn "$T/excl.sh" write_excludes
expect "user edit: kept on rewrite" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=cockpit* myapp* kernel "* ]]' _ "$T/dnf.conf"
sn "$T/excl.sh" remove_excludes
expect "user edit: restore writes the current entries with the original key" test "$(cat "$T/dnf.conf")" = $'[main]\nexclude=cockpit* myapp*'
expect "user edit: restore says so" grep -q 'changed since' <<<"$ERR"

# 7. A user entry that is also one of ours stays the user's after restore.
excl_case overlap '[main]\nexclude=kernel-devel cockpit*\n'
sn "$T/excl.sh" write_excludes
expect "overlap: written once" test "$(merged_line | tr ' ' '\n' | grep -cx 'kernel-devel')" = 1
sn "$T/excl.sh" remove_excludes
expect "overlap: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# 8. No final newline; and no [main] section at all.
excl_case noeol '[main]\nexclude=cockpit*'
sn "$T/excl.sh" write_excludes; sn "$T/excl.sh" remove_excludes
expect "no final newline: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"
excl_case nomain '# only a comment\n'
sn "$T/excl.sh" write_excludes
expect "no [main]: section added with the block" grep -qx '\[main\]' "$T/dnf.conf"
sn "$T/excl.sh" remove_excludes
expect "no [main]: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# 9. dry run changes nothing.
printf 'source "$SN_T/excl.sh"\nDRY_RUN=1\n' > "$T/excl-dry.sh"
excl_case dry '[main]\nexclude=cockpit*\n'
sn "$T/excl-dry.sh" write_excludes
expect "dry run: dnf.conf unchanged" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# ---------------------------------------------------------------------------
echo "# adopt is all-or-nothing"
# fortnite-on-linux present (timer enabled, override file), user exclude line,
# and a step after the timer was disabled fails: everything goes back.
adopt_reset enabled; echo "[x]" > "$T/overrides/80-fortnite-on-linux.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$T/dnf.orig"
printf 'source "$SN_T/adopt.sh"\nsave_state() { echo "simulated failure" >&2; return 1; }\n' > "$T/adopt-fail.sh"
sn "$T/adopt-fail.sh" adopt
expect "rollback: adopt fails" test "$RC" = 1
expect "rollback: fortnite timer was disabled first" grep -q 'disable --now fortnite-on-linux-update.timer' <<<"$(calls)"
expect "rollback: fortnite timer re-enabled" bash -c 'grep -A99 "disable --now fortnite" <<<"$1" | grep -q "enable --now fortnite-on-linux-update.timer"' _ "$(calls)"
expect "rollback: dnf.conf back byte for byte" cmp -s "$T/dnf.conf" "$T/dnf.orig"
expect "rollback: override file back in place" test -e "$T/overrides/80-fortnite-on-linux.repo" -a ! -e "$T/state/80-fortnite-on-linux.repo.bak"
expect "rollback: no merge state left" test ! -e "$T/state/dnf-excludes"
expect "rollback: says what it undid" grep -q 'undone: turned fortnite-on-linux' <<<"$OUT"

# A check that fails before any change: nothing is touched at all.
adopt_reset enabled; echo "[x]" > "$T/overrides/80-fortnite-on-linux.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$T/dnf.orig"
printf 'source "$SN_T/adopt.sh"\nexcludes_validate() { die "simulated: dnf rejects it"; }\n' > "$T/adopt-bad.sh"
sn "$T/adopt-bad.sh" adopt
expect "check fails first: adopt fails" test "$RC" = 1
expect "check fails first: fortnite timer back on" bash -c 'grep -A99 "disable --now fortnite" <<<"$1" | grep -q "enable --now fortnite-on-linux-update.timer"' _ "$(calls)"
expect "check fails first: dnf.conf unchanged" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# As on a real PC: exclude=cockpit*, fortnite-on-linux override, other override files left alone.
adopt_reset enabled; echo "[x]" > "$T/overrides/80-fortnite-on-linux.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$T/dnf.orig"
mkdir -p "$T/overrides"; echo "[y]" > "$T/overrides/99-config_manager.repo"
sn "$T/adopt.sh" adopt
expect "adopt with exclude=cockpit*: exit 0" test "$RC" = 0
expect "adopt with exclude=cockpit*: merged" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=cockpit* kernel "* ]]' _ "$T/dnf.conf"
expect "adopt: other override files untouched" test "$(cat "$T/overrides/99-config_manager.repo")" = "[y]"

# The merged excludes are written (and announced) once per adopt.
adopt_reset enabled; echo "[x]" > "$T/overrides/80-fortnite-on-linux.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"
sn "$T/adopt.sh" adopt --dry-run
expect "adopt --dry-run: exit 0" test "$RC" = 0
expect "adopt --dry-run: 'Holding…' printed once" test "$(grep -c 'Holding kernel and NVIDIA packages back' <<<"$OUT$ERR")" = 1
expect "adopt --dry-run: merged line shown once" test "$(grep -c 'would write the merged exclude line' <<<"$OUT$ERR")" = 1
adopt_reset disabled
sn "$T/adopt.sh" adopt --dry-run
expect "adopt --dry-run without fortnite-on-linux: 'Holding…' printed once" test "$(grep -c 'Holding kernel and NVIDIA packages back' <<<"$OUT$ERR")" = 1

# ---------------------------------------------------------------------------
echo "# remove-fortnite-on-linux"
cat > "$T/rm-old.sh" <<'EOF'
source "$SN_T/common.sh"
OLD_TOOL_SCRIPT="$SN_T/old/sbin/fortnite-on-linux"
OLD_TOOL_UNIT_DIR="$SN_T/old/units"
systemctl() {
  echo "systemctl $*" >> "$SN_T/systemctl_calls"
  case $1 in
    is-enabled) [[ -e $SN_T/old_timer_on ]] ;;
    daemon-reload) [[ ! -e $SN_T/reload_fails ]] ;;
    *) return 0 ;;
  esac
}
EOF
old_reset() {
  rm -rf "${T:?}/old" "${T:?}/state" "${T:?}/overrides/80-fortnite-on-linux.repo" "${T:?}/old_timer_on" "${T:?}/reload_fails" "${T:?}/systemctl_calls"
  mkdir -p "$T/old/sbin" "$T/old/units" "$T/state"
  printf '#!/bin/bash\nunit=fortnite-on-linux-update\n' > "$T/old/sbin/fortnite-on-linux"
  chmod 0755 "$T/old/sbin/fortnite-on-linux"
  printf '[Service]\nExecStart=/usr/local/sbin/fortnite-on-linux --auto\n' > "$T/old/units/fortnite-on-linux-update.service"
  printf '[Timer]\nOnCalendar=daily\n' > "$T/old/units/fortnite-on-linux-update.timer"
  echo "[unrelated]" > "$T/old/units/other.service"
  echo "KVER=x" > "$T/state/state"
  echo "[x]" > "$T/state/80-fortnite-on-linux.repo.bak"
  ( cd "$T/old" && find . -type f | sort | xargs sha256sum ) > "$T/old.sums"
}
old_unchanged() { ( cd "$T/old" && find . -type f | sort | xargs sha256sum ) | cmp -s - "$T/old.sums"; }

old_reset
sn "$T/rm-old.sh" remove-fortnite-on-linux
expect "remove: refuses without --yes when there's no terminal" test "$RC" = 1
expect "remove: nothing removed without confirmation" old_unchanged

old_reset
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: exit 0" test "$RC" = 0
expect "remove: script gone" test ! -e "$T/old/sbin/fortnite-on-linux"
expect "remove: service and timer gone" test ! -e "$T/old/units/fortnite-on-linux-update.service" -a ! -e "$T/old/units/fortnite-on-linux-update.timer"
expect "remove: other unit files untouched" test "$(cat "$T/old/units/other.service")" = "[unrelated]"
expect "remove: override backup kept" test -e "$T/state/80-fortnite-on-linux.repo.bak"
expect "remove: daemon-reload run" grep -qx 'systemctl daemon-reload' "$T/systemctl_calls"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove again: says it's already removed" grep -q 'already removed' <<<"$OUT$ERR"

old_reset; echo "[x]" > "$T/overrides/80-fortnite-on-linux.repo"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove before adopt (override active): refused" test "$RC" = 1
expect "remove before adopt: nothing removed" old_unchanged

old_reset; touch "$T/old_timer_on"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove while its timer is on: refused" test "$RC" = 1 -a -e "$T/old/sbin/fortnite-on-linux"

old_reset; rm -f "$T/state/state"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove when not managing the driver: refused" test "$RC" = 1 -a -e "$T/old/sbin/fortnite-on-linux"

old_reset; printf '#!/bin/bash\necho something else\n' > "$T/old/sbin/fortnite-on-linux"
( cd "$T/old" && find . -type f | sort | xargs sha256sum ) > "$T/old.sums"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: a script that isn't the old tool's: refused" test "$RC" = 1
expect "remove: refused means nothing removed" old_unchanged

old_reset; touch "$T/reload_fails"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: daemon-reload fails: exit 1" test "$RC" = 1
expect "remove: rollback puts every file back byte for byte" old_unchanged
expect "remove: rollback keeps the script executable" test -x "$T/old/sbin/fortnite-on-linux"
expect "remove: rollback says so" grep -q 'undone: put' <<<"$OUT"

# The list the app shows is what the removal deletes.
for tool in fortnite-on-linux nvidia-flatpak-sync; do
  old_reset; mkdir -p "$T/old/fortnite-data" "$T/old/bin" "$T/old/log"
  echo "nvidia-flatpak-sync.sh" > "$T/old/units/nvidia-flatpak-sync.service"; echo "# nvidia-flatpak-sync" > "$T/old/bin/nvidia-flatpak-sync.sh"
  echo x > "$T/old/log/nvidia-flatpak-sync.log"
  printf 'source "$SN_T/rm-old.sh"\nowner_uid() { echo 0; }\n' > "$T/rm-list.sh"
  printf 'source "$SN_T/rm-old.sh"\nmain() { old_tool_files "$@"; }\n' > "$T/list-old.sh"
  sn "$T/list-old.sh" "$tool"; listed=$(sort <<<"$OUT")
  sn "$T/rm-list.sh" "remove-$tool" --yes
  expect "$tool: the list is exactly what gets removed" test -n "$listed" -a "$(sed -n 's/^    removed: //p' <<<"$OUT" | sort)" = "$listed"
done
old_reset

# ---------------------------------------------------------------------------
echo "# fedora-updates"
cat > "$T/fu.sh" <<'EOF'
source "$SN_T/common.sh"
WORK_BASE="$SN_T/tmp"
rpm() { cat "$SN_T/fu/pkgs"; }
dnf() {
  echo "dnf $*" >> "$SN_T/fu/calls"
  case "$*" in
    *--assumeno*) if [[ -e $SN_T/fu/none ]]; then echo "Nothing to do."; return 0; fi; cat "$SN_T/fu/upgrade"; return 1 ;;
    *--downloadonly*) [[ ! -e $SN_T/fu/offline ]] ;;
    *) if [[ -e $SN_T/fu/front-end-dies ]]; then kill -TERM $$; kill -HUP $$; fi
       [[ ! -e $SN_T/fu/refused ]] || { echo "Transaction failed"; return 1; }
       echo curl-8.21.0-12.fc45.x86_64 > "$SN_T/fu/pkgs"
       if [[ -e $SN_T/fu/script ]]; then echo ">>> [RPM] %posttrans(x) scriptlet failed, exit status 1"; fi ;;
  esac
}
EOF
fu() {  # FLAG...
  rm -rf "${T:?}/fu" "${T:?}/state"; mkdir -p "$T/fu" "$T/state"; echo boot-U > "$M/boot_id"
  echo curl-8.21.0-10.fc45.x86_64 > "$T/fu/pkgs"; printf ' Upgrading:  2 packages\nNeed to download 729 KiB.\n' > "$T/fu/upgrade"
  local f; for f in "$@"; do touch "$T/fu/$f"; done
  sn "$T/fu.sh" fedora-updates --yes --progress
}
fu_untouched() { [[ $(cat "$T/fu/pkgs") == *-10.fc45* && ! -e $T/state/requests ]]; }
fu
expect "fedora-updates: exit 20, restart recorded" test "$RC:$(cat "$T/state/requests")" = "20:UPDATES=boot-U"
expect "fedora-updates: looks, downloads, then installs" test "$(paste -sd'|' "$T/fu/calls")" = "dnf upgrade --refresh --assumeno|dnf upgrade -y --downloadonly|dnf upgrade -y"
expect "fedora-updates: the size is dnf's" grep -qx "@@PROGRESS 2 3 Downloading 2 updates (729 KiB)" <<<"$OUT"
fu none;    expect "fedora-updates, none: exit 0, no restart" eval '[[ $RC = 0 ]] && fu_untouched'
fu offline; expect "fedora-updates, download fails: exit 42, nothing installed" eval '[[ $RC = 42 && $(wc -l < "$T/fu/calls") = 2 ]] && fu_untouched'
fu refused; expect "fedora-updates, dnf refuses: exit 42, nothing changed" eval '[[ $RC = 42 ]] && fu_untouched'
fu script;  expect "fedora-updates, a package script fails: exit 1, but a restart is due" test "$RC:$(cat "$T/state/requests")" = "1:UPDATES=boot-U"
fu front-end-dies; expect "fedora-updates: finishes if the app is gone" test "$RC:$(cat "$T/state/requests")" = "20:UPDATES=boot-U"
sn "$T/fu.sh" fedora-updates --json; expect "fedora-updates --json: usage error" test "$RC" = 2

echo "# restart --mok-timeout"
cat > "$T/rs.sh" <<'EOF'
source "$SN_T/common.sh"
have_efi() { return 0; }
mokutil() { echo "mokutil $*" >> "$SN_T/rs_calls"; [[ ! -e $SN_T/rs_fails ]]; }
systemctl() { echo "systemctl $*" >> "$SN_T/rs_calls"; }
EOF
: > "$T/rs_calls"; sn "$T/rs.sh" restart --mok-timeout 25
expect "restart: sets the timeout, then restarts" test "$RC:$(paste -sd'|' "$T/rs_calls")" = "0:mokutil --timeout 25|systemctl reboot"
: > "$T/rs_calls"
for n in 9 31 -1 08 abc 100; do sn "$T/rs.sh" restart --mok-timeout "$n"; expect "restart --mok-timeout $n: usage error" test "$RC" = 2; done
sn "$T/rs.sh" restart; expect "restart without a timeout: usage error" test "$RC" = 2
sn "$T/rs.sh" status --mok-timeout 20; expect "--mok-timeout elsewhere: usage error" test "$RC" = 2
expect "... and none of them did anything" test ! -s "$T/rs_calls"
touch "$T/rs_fails"; sn "$T/rs.sh" restart --mok-timeout 25
expect "restart: the timeout can't be set, so no restart" test "$RC:$(cat "$T/rs_calls")" = "1:mokutil --timeout 25"
rm -rf "${T:?}/fu" "${T:?}/state" "${T:?}/rs_fails" "${M:?}/boot_id"

# ---------------------------------------------------------------------------
echo "# restore --password-stdin"
sn - restore --password-stdin
expect "restore --password-stdin without --yes: usage error" test "$RC" = 2
# The switch to RPM Fusion's driver. $R/pkgs: what's installed, as
# NAME ARCH EPOCH:VERSION-RELEASE VENDOR. R holds one file per thing that goes wrong.
R="$T/rf"
cat > "$T/restore.sh" <<'EOF'
source "$SN_T/common.sh"
R="$SN_T/rf" K=7.3.6-300.fc45.x86_64 WORK_BASE="$SN_T/tmp"
BOOT_DIR="$R/boot" MODULES_DIR="$R/modules" MODPROBE_DIRS=("$R/modprobe.d") CACHE_DIR="$R/cache" DNF_CONF="$R/dnf.conf"
have_efi() { return 0; }
network_works() { [[ ! -e $R/no-net ]]; }
fetch_kernel() {
  [[ "${KERNEL_NAMES[*]}" == "kernel-devel kernel-devel-matched" ]] || echo "wrong kernel packages" >> "$R/log"
  if grep -q '^kernel-devel ' "$R/pkgs"; then KERNEL_FILES=(); else KERNEL_FILES=(/k/kernel-devel-$1.rpm); fi
}
nevras() { awk '{ sub(/^0:/, "", $3); print $1 "-" $3 "." $2 }' "$R/pkgs"; }
rpm() {
  case "$*" in
    "-qa --qf %{NEVRA}"*) nevras ;;
    "-qa --qf %{NAME}\\t"*) awk -v OFS='\t' '/nvidia/ { v = $4; gsub(/_/, " ", v); print $1, $2, $3, v }' "$R/pkgs" ;;
    "-q --qf %{NEVRA}"*) shift 3; local n; for n in "$@"; do nevras | grep "^$n-[0-9]"; done ;;
    "-q "*) shift; local n; for n in "$@"; do grep -q "^$n " "$R/pkgs" || return 1; done ;;
    *) return 1 ;;
  esac
}
plan() {  # "ACTION REPO NEVRA" lines
  mkdir -p "$store"; jq -Rn '{rpms: [inputs | split(" ") | {nevra: .[2], action: .[0], repo_id: .[1]}]}' > "$store/transaction.json"
}
drop() { grep -vE "$1" "$R/pkgs" > "$R/pkgs.new"; mv "$R/pkgs.new" "$R/pkgs"; }
dnf() {
  local a store="" all=" $* "
  for a in "$@"; do case $a in --store=*) store=${a#*=} ;; esac; done
  if [[ -n $store && -e $R/new-key ]]; then echo key > "$R/keys"; fi
  case $all in
    *" repolist "*) [[ -e $R/no-repo ]] || printf 'repo id  repo name\nrpmfusion-nonfree-updates  RPM Fusion\n'; return 0 ;;
    *" repoquery "*) [[ ! -e $R/no-net ]] || return 0
      printf '%s\t%s\t3:620.73.04-1.fc45\n' akmod-nvidia x86_64 xorg-x11-drv-nvidia-cuda x86_64 xorg-x11-drv-nvidia-libs x86_64 \
        xorg-x11-drv-nvidia-libs i686 nvidia-settings x86_64 kmod-nvidia x86_64
      printf 'nvidia-modprobe\tx86_64\t3:620.85.02-1.fc45\n'; return 0 ;;
    *" download "*) for a in "$@"; do case $a in --destdir=*) : > "${a#*=}/akmod-nvidia-620.73.04.rpm" ;; esac; done; return 0 ;;
    *" remove "*)
      if [[ $store && $all == *" akmods-"* ]]; then shift 5; printf 'Remove @System %s\n' "$@" | plan; return 0; fi
      if [[ $store ]]; then { echo "Remove @System nvidia-driver-3:1-1.x86_64"; echo "Remove @System cuda-tools-1-1.x86_64"; } | plan; return 0; fi
      echo "remove tools" >> "$R/log"; drop '^(akmods|kernel-devel|xorg-x11-drv-nvidia-kmodsrc) '; return 0 ;;
    *" install "*)
      echo "install tools" >> "$R/log"
      printf '%s\n' "akmods noarch 0:0.6.2-14 Fedora" "kernel-devel x86_64 0:${K%.x86_64} Fedora" "xorg-x11-drv-nvidia-kmodsrc x86_64 3:620.73.04-1.fc45 RPM_Fusion" >> "$R/pkgs"; return 0 ;;
  esac
  [[ $all == *" do -y --allowerasing "* ]] || { echo "unexpected: $*" >> "$R/log"; return 1; }
  if [[ $store ]]; then
    echo "--action${all#*--action}" > "$R/do"
    [[ ! -e $R/unresolvable ]] || { echo "Problem: conflicting requests"; return 1; }
    [[ ! -e $R/download-fails ]] || { echo "Curl error"; return 1; }
    ! grep -q '^akmod-nvidia ' "$R/pkgs" || return 0
    { printf 'Install rf %s-3:620.73.04-1.fc45.x86_64\n' akmod-nvidia xorg-x11-drv-nvidia xorg-x11-drv-nvidia-kmodsrc
      echo "Install fedora akmods-0.6.2-14.noarch"; echo "Install @commandline kernel-devel-$K"
      echo "Downgrade rf nvidia-settings-3:620.73.04-1.fc45.x86_64"; echo "Remove @System cuda-tools-1-1.x86_64"
      [[ ! -e $R/removes-more ]] || echo "Remove @System steam-1-1.i686"
      [[ ! -e $R/new-kernel ]] || echo "Install updates kernel-core-7.3.7-300.fc45.x86_64"
      [[ ! -e $R/needs-updates ]] || echo "Upgrade updates mesa-libGL-2-1.x86_64"; } | plan
    return 0
  fi
  if [[ $all == *" --setopt=tsflags=test "* ]]; then
    echo "test$([[ $all != *kmod-nvidia-7.3.6* ]] || echo " with the module")" >> "$R/log"
    [[ ! -e $R/file-conflict ]] || { echo "  - file /x from install of a-1-1.x86_64 conflicts with file from package cuda-nvml-devel-13-1.x86_64"; return 1; }
    return 0
  fi
  echo "swap" >> "$R/log"; excludes_installed && echo "held" >> "$R/log"
  [[ ! -e $R/swap-fails ]] || return 1
  drop 'negativo17|^kmod-nvidia '; rm -f "${MODULES_DIR:?}/${K:?}/nvidia.ko.xz"
  [[ ! -e $R/swap-stops ]] || return 1
  printf '%s\n' "akmod-nvidia x86_64 3:620.73.04-1.fc45 RPM_Fusion" "xorg-x11-drv-nvidia x86_64 3:620.73.04-1.fc45 RPM_Fusion" \
    "kmod-nvidia-$K x86_64 3:620.73.04-1.fc45 (none)" >> "$R/pkgs"
  echo rf > "$MODULES_DIR/$K/nvidia.ko.xz"
  [[ -e $R/nouveau-on ]] || echo "blacklist nouveau" > "$R/modprobe.d/x.conf"
}
rpmkeys() { if [[ $1 == --list ]]; then cat "$R/keys" 2>/dev/null || true; return 0; fi; [[ ! -e $R/bad-signature ]]; }
rpm2cpio() { echo "$1"; }
cpio() {
  local f; f=$(cat)
  if [[ $f == *akmod-nvidia* ]]; then mkdir -p usr/src/akmods; : > usr/src/akmods/nvidia-kmod.src.rpm
  else mkdir -p "lib/modules/$K/extra"; if [[ -e $R/odd-module ]]; then echo odd; else echo rf; fi > "lib/modules/$K/extra/nvidia.ko.xz"; fi
}
chown() { :; }
runuser() {
  echo "build as ${!#}" >> "$R/log"; [[ ! -e $R/build-fails ]] || return 1
  : > "$BUILD_DIR/out/kmod-nvidia-$K-620.73.04-1.fc45.x86_64.rpm"
}
modinfo() {
  local kind; kind=$(cat "$3")
  case "$2 $kind" in
    "version rf") echo 620.73.04 ;; "version "*) echo 620.85.02 ;; vermagic*) echo "$K SMP" ;;
    "signer rf") echo my-pc_1 ;; signer*) echo "ublue kernel" ;;
  esac
}
openssl() { if [[ $1 == x509 ]]; then echo "subject=CN=my-pc_1"; else command openssl "$@"; fi; }
kmodgenca() { echo "new key" >> "$R/log"; : > "$AKMODS_CERT"; }
depmod() { :; }
dracut() { echo "dracut" >> "$R/log"; [[ ! -e $R/dracut-fails ]]; }
grubby() { if [[ $1 == --default-kernel ]]; then echo "$BOOT_DIR/vmlinuz-$(cat "$R/default")"; fi; }
mokutil() {
  case $1 in
    --generate-hash) local p; IFS= read -r p; openssl passwd -6 -stdin <<<"$p" ;;
    --test-key) if [[ -e $R/enrolled ]]; then echo "is already enrolled"; return 1; elif [[ -e $R/queued ]]; then echo "already in the enrollment request"; return 1; fi; echo "is not enrolled" ;;
    --import) echo "mokutil $*" >> "$R/log"; [[ ! -e $R/import-fails ]] || return 1; : > "$R/queued" ;;
    --revoke-import) rm -f "${R:?}/queued" ;;
    --list-new) [[ ! -e $R/queued ]] || echo "  Subject: CN=my-pc_1" ;;
  esac
}
EOF
# Sets the hold first, with the real dnf checking dnf.conf.
printf 'source "$SN_T/common.sh"\nDNF_CONF="$SN_T/rf/dnf.conf"\nmain() { write_excludes; protect_backend; }\n' > "$T/rf-hold.sh"
rf_reset() {  # the things that go wrong...
  local k=7.3.6-300.fc45.x86_64 f
  rm -rf "${T:?}/rf" "${T:?}/state" "${T:?}/protected.d" "${M:?}/akmods-key.der"; mkdir -p "$R/boot" "$R/modules/$k" "$R/modprobe.d" "$T/state"
  echo "$k" > "$R/default"; echo ub > "$R/modules/$k/nvidia.ko.xz"; : > "$R/boot/vmlinuz-$k"; : > "$R/boot/initramfs-$k.img"
  printf '%s\n' "bash x86_64 0:5.3-1 Fedora" "cuda-tools x86_64 0:1-1 NVIDIA" "kmod-nvidia x86_64 3:620.85.02-2.fc45 (none)" \
    "nvidia-driver x86_64 3:620.85.02-1.fc45 negativo17.org" "nvidia-driver-common i686 3:620.85.02-1.fc45 negativo17.org" \
    "nvidia-settings x86_64 3:620.85.02-1.fc45 negativo17.org" "nvidia-modprobe x86_64 3:620.85.02-1.fc45 negativo17.org" \
    "libnvidia-container1 x86_64 0:1.18-1 NVIDIA" > "$R/pkgs"
  printf '[main]\nexclude=cockpit*\n' > "$R/dnf.conf"; cp "$R/dnf.conf" "$R/dnf.orig"
  sn "$T/rf-hold.sh"; echo "KVER=x" > "$T/state/state"
  cp "$R/pkgs" "$R/pkgs.before"; cp "$R/dnf.conf" "$R/dnf.held"; : > "$R/log"
  for f in "$@"; do : > "$R/$f"; done
}
rf_run() { SN_STDIN="$T/pw" sn "$T/restore.sh" restore --yes --password-stdin --progress; }
rf_held() { cmp -s "$R/dnf.conf" "$R/dnf.held" && [[ -e $T/protected.d/nv-guardian.conf && -e $T/state/state ]]; }
rf_kept() { rf_held && cmp -s "$R/pkgs" "$R/pkgs.before" && [[ $(cat "$R/modules/7.3.6-300.fc45.x86_64/nvidia.ko.xz") == ub && ! -e $R/queued ]]; }

rf_reset; SN_STDIN="$T/pw" sn "$T/restore.sh" restore --dry-run --yes --password-stdin
expect "rpmfusion dry run: exit 0, changes nothing" eval '[[ $RC = 0 && ! -s $R/log ]] && rf_kept'
expect "rpmfusion dry run: shows the plan" grep -q 'downgrade  nvidia-settings-3:620.73.04' <<<"$OUT"
rf_reset; rf_run
expect "rpmfusion: exit 0" test "$RC" = 0
expect "rpmfusion: tested, built, tested again, key queued, then one swap under the hold" test "$(sed 's/ --import.*//' "$R/log" | paste -sd,)" = "test,install tools,new key,build as akmods,mokutil,test with the module,swap,held,dracut"
expect "rpmfusion: one transaction; same name is replaced, same version reinstalled, our modules always removed" test "$(cat "$R/do")" = "--action=remove kmod-nvidia.x86_64 nvidia-driver.x86_64 nvidia-driver-common.i686 --action=reinstall nvidia-modprobe-3:620.85.02-1.fc45.x86_64 --action=install akmod-nvidia-3:620.73.04-1.fc45.x86_64 xorg-x11-drv-nvidia-cuda-3:620.73.04-1.fc45.x86_64 xorg-x11-drv-nvidia-libs-3:620.73.04-1.fc45.i686 nvidia-settings-3:620.73.04-1.fc45.x86_64 /k/kernel-devel-7.3.6-300.fc45.x86_64.rpm "
expect "rpmfusion: container tools stay" grep -q '^libnvidia-container1 ' "$R/pkgs"
expect "rpmfusion: hold, protection and state go at the end" eval 'cmp -s "$R/dnf.conf" "$R/dnf.orig" && [[ ! -e $T/protected.d/nv-guardian.conf && ! -e $T/state/state ]]'
expect "restore: akmods key queued with a hash file (no prompt)" grep -q -- 'mokutil --import .*akmods-key.der --hash-file ' "$R/log"
expect "restore: password never printed" bash -c '! grep -qF "$1" <<<"$2$3"' _ "$PW" "$OUT" "$ERR"
expect "restore: hash file wiped" bash -c '! ls "$1"/nv-guardian-hash.* >/dev/null 2>&1' _ "$T"
expect "rpmfusion: no build or work folder left" bash -c '! ls -d "$1"/tmp/nv-guardian* >/dev/null 2>&1' _ "$T"

# Stopped by the checks: nothing was touched.
while read -r what code; do
  rf_reset "$what"; rf_run
  expect "rpmfusion, $what: exit $code, nothing touched" eval '[[ $RC = "$code" ]] && rf_kept && ! grep -qE "tools|swap|mokutil" "$R/log"'
done <<'EOF'
no-repo 1
no-net 42
download-fails 42
unresolvable 47
file-conflict 47
removes-more 47
new-kernel 47
needs-updates 45
EOF
rf_reset file-conflict; rf_run
expect "rpmfusion: names the package in the way" grep -q 'next to: cuda-nvml-devel-13-1.x86_64' <<<"$ERR"
expect "... and no word about a signing key that was there before" eval '[[ $OUT$ERR != *"signing key"* ]]'
rf_reset file-conflict; : > "$R/new-key"; rf_run
expect "the check added RPM Fusion's signing key: the details say so" eval '[[ $RC != 0 && $OUT$ERR == *"dnf added RPM Fusion"*"signing key"* ]]'
rf_reset no-repo; rf_run
expect "rpmfusion: says to turn RPM Fusion on" grep -q 'enable RPM Fusion nonfree first' <<<"$ERR"
rf_reset; echo 7.0-custom > "$R/default"; rf_run
expect "rpmfusion, not a Fedora kernel: nothing touched" eval '[[ $RC = 1 ]] && rf_kept'
# Failed before the swap, or the swap did nothing: our driver is as it was.
for what in build-fails odd-module bad-signature import-fails swap-fails; do
  rf_reset "$what"; rf_run
  expect "rpmfusion, $what: exit 48, driver and hold as before, tools removed again" eval '[[ $RC = 48 && $OUT != *@@LEFT* ]] && rf_kept && grep -q "remove tools" "$R/log"'
done
# Failed after it: the hold stays, and the state is spelled out.
for what in swap-stops dracut-fails nouveau-on; do
  rf_reset "$what"; rf_run
  expect "rpmfusion, $what: exit 44, hold stays, says how it is" eval '[[ $RC = 44 && $OUT == *"@@LEFT 5 of the 5 packages of the signed driver were removed."* && $OUT == *"@@LEFT Updates for the kernel and the driver are still on hold."* && $OUT$ERR == *"nv-guardian-cli update"* ]] && rf_held'
done
rf_reset swap-stops; rf_run
expect "rpmfusion, stopped half way: says there's no driver" eval '[[ $OUT == *"@@LEFT RPM Fusion"*"completely installed."* && $OUT == *"@@LEFT There is no NVIDIA driver"* ]]'
rf_reset dracut-fails; rf_run; rm -f "${T:?}/rf/dracut-fails"; : > "$R/log"; rf_run
expect "rpmfusion: a second run finishes it without another swap" eval '[[ $RC = 0 ]] && ! grep -qE "swap|build" "$R/log" && cmp -s "$R/dnf.conf" "$R/dnf.orig"'
rf_reset enrolled; rf_run
expect "rpmfusion, key already approved: no new request" eval '[[ $RC = 0 ]] && ! grep -q mokutil "$R/log"'

# ---------------------------------------------------------------------------
echo "# flatpak-sync (fake flatpak: system + user installations, a remote)"
# State: $T/fp/<installation> lines "ID<TAB>BRANCH<TAB>ORIGIN"; $T/fp/flathub
# lists the IDs the remote has. Flags: fp_offline, fp_install_fails.
cat > "$T/fp.sh" <<'EOF'
source "$SN_T/common.sh"
main() { "$@"; }
systemctl() { echo "$1 ${!#}" >> "$SN_T/fp_units"; [[ ! -e $SN_T/fp_no_systemd ]]; }
flatpak() {
  if [[ $1 == --default-arch ]]; then echo x86_64; return 0; fi
  local inst=system
  [[ $1 == --user ]] && inst="user-${FP_USER:-me}"
  shift
  local db="$SN_T/fp/$inst" id ref
  echo "flatpak $inst $*" >> "$SN_T/fp_calls"
  case $1 in
    list) cat "$db" 2>/dev/null || true ;;
    remotes) echo flathub ;;
    remote-info)
      if [[ -e $SN_T/fp_offline ]]; then echo "error: Unable to load summary from remote $2: Could not resolve hostname" >&2; return 1; fi
      id=${3#runtime/}; id=${id%%/*}
      if grep -qx -- "$id" "$SN_T/fp/flathub"; then return 0; fi
      echo "error: No such ref '$3' in remote $2" >&2; return 1 ;;
    install)
      [[ -e $SN_T/fp_install_fails ]] && { echo "error: install failed" >&2; return 1; }
      ref=${5#runtime/}; printf '%s\t%s\t%s\n' "${ref%%/*}" "${ref##*/}" "$4" >> "$db" ;;
    uninstall)
      ref=${4#runtime/}; id=${ref%%/*}
      grep -v "^$id	" "$db" > "$db.new" || true; mv "$db.new" "$db" ;;
  esac
}
EOF
cat > "$T/fp-root.sh" <<'EOF'
source "$SN_T/fp.sh"
is_root() { return 0; }
getent() { printf 'alice:x:1000:1000::%s:/bin/bash\nbob:x:1001:1001::%s:/bin/bash\n' "$SN_T/home/alice" "$SN_T/home/bob"; }
runuser() { local u=$2; shift 3; if [[ $1 == env ]]; then shift 2; fi; FP_USER=$u "$@"; }
EOF
fp_reset() {
  rm -rf "${T:?}/fp" "${T:?}/fpsys" "${T:?}/fp_calls" "${T:?}/fp_offline" "${T:?}/fp_install_fails" "${T:?}/home" "${T:?}/state" "${T:?}/fp_no_systemd"
  : > "$T/fp_units"
  mkdir -p "$T/fp" "$T/state"
  : > "$T/have_flatpak"
  printf 'org.freedesktop.Platform.GL.nvidia-620-85-02\t1.4\tflathub\norg.freedesktop.Platform.GL32.nvidia-620-85-02\t1.4\tflathub\norg.freedesktop.Platform.VAAPI.nvidia\t25.08\tflathub\norg.freedesktop.Platform.VAAPI.nvidia\t26.08\tflathub\n' > "$T/fp/system"
  printf '%s\n' org.freedesktop.Platform.GL.nvidia-620-85-02 org.freedesktop.Platform.GL32.nvidia-620-85-02 \
    org.freedesktop.Platform.GL.nvidia-625-10-01 org.freedesktop.Platform.GL32.nvidia-625-10-01 > "$T/fp/flathub"
}
fp_ids() { cut -f1 "$T/fp/$1" | LC_ALL=C sort | paste -sd' '; }
fp_service() { test "$(tail -n1 "$T/fp_units")" = "${1:+$1 nv-guardian-flatpak.service}"; }   # "": never touched
vaapi_untouched() { ! grep -E '(install|uninstall).*VAAPI' "$T/fp_calls"; }

rm -f "$T/have_flatpak"
sn "$T/fp.sh" cmd_flatpak_sync
expect "no Flatpak: exit 0, says so" bash -c '[[ $1 == 0 && $2 == *"Flatpak isn'"'"'t installed"* ]]' _ "$RC" "$OUT"

fp_reset
cat > "$T/fp-prep.sh" <<'EOF'
source "$SN_T/fp.sh"
FP_PREPARE=625.10.01
EOF
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "prepare: exit 0" test "$RC" = 0
expect "prepare: new GL and GL32 installed, old ones kept" test "$(fp_ids system)" = "org.freedesktop.Platform.GL.nvidia-620-85-02 org.freedesktop.Platform.GL.nvidia-625-10-01 org.freedesktop.Platform.GL32.nvidia-620-85-02 org.freedesktop.Platform.GL32.nvidia-625-10-01 org.freedesktop.Platform.VAAPI.nvidia org.freedesktop.Platform.VAAPI.nvidia"
expect "prepare: installed from the remote that has it, same branch" grep -q 'flatpak system install -y --noninteractive flathub runtime/org.freedesktop.Platform.GL.nvidia-625-10-01/x86_64/1.4' "$T/fp_calls"
expect "prepare: nothing removed" bash -c '! grep -q uninstall "$1"' _ "$T/fp_calls"
expect "prepare: pending version recorded" test "$(cat "$T/state/flatpak-pending")" = 625.10.01
expect "prepare: the service for after the restart is turned on" fp_service enable
expect "prepare: VAAPI never touched" vaapi_untouched

expect "prepare: says installed, not already installed" eval '[[ $OUT == *"system: org.freedesktop.Platform.GL.nvidia-625-10-01 installed"* && $OUT != *"already installed"* ]]'

# After the reboot into 625: prune 620, keep VAAPI.
echo 625.10.01 > "$T/nvidia_version"
printf 'KVER=7.4.2-200.fc45.x86_64\nDRIVER_VER=625.10.01\n' > "$T/state/state"
cat > "$T/fp-fin.sh" <<'EOF'
source "$SN_T/fp.sh"
FP_FINISH=1
EOF
sn "$T/fp-fin.sh" cmd_flatpak_sync
expect "finish: exit 0" test "$RC" = 0
expect "finish: old runtimes pruned, VAAPI kept" test "$(fp_ids system)" = "org.freedesktop.Platform.GL.nvidia-625-10-01 org.freedesktop.Platform.GL32.nvidia-625-10-01 org.freedesktop.Platform.VAAPI.nvidia org.freedesktop.Platform.VAAPI.nvidia"
expect "finish: pending cleared" test ! -e "$T/state/flatpak-pending"
expect "finish: VAAPI never touched" vaapi_untouched
expect "finish: the service is off again" fp_service disable
fp_reset; : > "$T/fp_no_systemd"; sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "prepare, the service can't be turned on: says what to run instead" eval '[[ -e $T/state/flatpak-pending ]] && grep -q "flatpak-sync --finish" <<<"$ERR"'

# Flathub hasn't published the runtime yet: warn, keep what's there.
fp_reset
grep -v 625 "$T/fp/flathub" > "$T/fp/fh" && mv "$T/fp/fh" "$T/fp/flathub"
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "missing on the remote: exit 1" test "$RC" = 1
expect "missing on the remote: says Flathub hasn't published it" grep -q 'no Flatpak remote has org.freedesktop.Platform.GL.nvidia-625-10-01' <<<"$ERR"
expect "missing on the remote: old runtimes kept" grep -q 'GL.nvidia-620-85-02' "$T/fp/system"
echo 625.10.01 > "$T/nvidia_version"
printf 'DRIVER_VER=625.10.01\n' > "$T/state/state"
sn "$T/fp-fin.sh" cmd_flatpak_sync
expect "missing on the remote: finish never removes the only runtime" test "$(grep -c 'nvidia-620-85-02' "$T/fp/system")" = 2

# Install fails: the old runtime is kept (the old tool removed it anyway).
fp_reset; : > "$T/fp_install_fails"
echo 625.10.01 > "$T/nvidia_version"; printf 'DRIVER_VER=625.10.01\n' > "$T/state/state"
sn "$T/fp-fin.sh" cmd_flatpak_sync
expect "install fails: exit 1" test "$RC" = 1
expect "install fails: old runtimes kept" test "$(grep -c 'nvidia-620-85-02' "$T/fp/system")" = 2
expect "install fails: nothing uninstalled" bash -c '! grep -q uninstall "$1"' _ "$T/fp_calls"

# Offline: can't look it up; nothing changes.
fp_reset; : > "$T/fp_offline"
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "offline: says it couldn't look it up" grep -q "couldn't look up" <<<"$ERR"
expect "offline: runtimes unchanged" test "$(wc -l < "$T/fp/system")" = 4

# System + user installations (as root: every user that has NVIDIA runtimes).
fp_reset
mkdir -p "$T/home/alice/.local/share/flatpak/runtime/org.freedesktop.Platform.GL.nvidia-620-85-02" "$T/home/bob"
printf 'org.freedesktop.Platform.GL.nvidia-620-85-02\t1.4\tflathub\n' > "$T/fp/user-alice"
printf 'source "$SN_T/fp-root.sh"\nFP_PREPARE=625.10.01\n' > "$T/fp-root-prep.sh"
sn "$T/fp-root-prep.sh" cmd_flatpak_sync
expect "user + system: exit 0" test "$RC" = 0
expect "user + system: system updated" grep -q 'GL.nvidia-625-10-01' "$T/fp/system"
expect "user + system: alice's own installation updated" test "$(fp_ids user-alice)" = "org.freedesktop.Platform.GL.nvidia-620-85-02 org.freedesktop.Platform.GL.nvidia-625-10-01"
expect "user + system: no GL32 forced into a user install that had none" bash -c '! grep -q GL32 "$1"' _ "$T/fp/user-alice"
expect "user + system: bob (no NVIDIA runtimes) left alone" bash -c '! grep -q user-bob "$1"' _ "$T/fp_calls"

# Booted an older kernel: no download, no delete of the newer runtime.
fp_reset
printf 'org.freedesktop.Platform.GL.nvidia-610-1-1\t1.4\tflathub\n' >> "$T/fp/system"
printf 'org.freedesktop.Platform.GL.nvidia-625-10-01\t1.4\tflathub\norg.freedesktop.Platform.GL32.nvidia-625-10-01\t1.4\tflathub\n' >> "$T/fp/system"
echo 620.85.02 > "$T/nvidia_version"; printf 'DRIVER_VER=625.10.01\n' > "$T/state/state"
sn "$T/fp-fin.sh" cmd_flatpak_sync
expect "older kernel: exit 0" test "$RC" = 0
expect "older kernel: nothing downloaded" bash -c '! grep -q " install " "$1"' _ "$T/fp_calls"
expect "older kernel: both 620 and 625 kept" test "$(grep -c -e 620-85-02 -e 625-10-01 "$T/fp/system")" = 4
NO_RT() { printf 'org.freedesktop.Platform.VAAPI.nvidia\t25.08\tflathub\n' > "$T/fp/system"; }
expect "older kernel: only the version older than both removed" bash -c '! grep -q 610-1-1 "$1"' _ "$T/fp/system"

# No NVIDIA runtimes: the request is cleared after the restart, driver loaded or not.
printf 'source "$SN_T/fp-fin.sh"\nREBOOT_FLAG="$SN_T/fp_reboot"\n' > "$T/fp-norun.sh"
for loaded in "" 625.10.01; do
  fp_reset; NO_RT; rm -f "$T/nvidia_version" "$T/fp_reboot"
  [[ -z $loaded ]] || echo "$loaded" > "$T/nvidia_version"
  printf 'DRIVER_VER=625.10.01\n' > "$T/state/state"
  sn "$T/fp-prep.sh" cmd_flatpak_sync
  expect "no runtimes (loaded: ${loaded:-no}): prepare still records the request" test -e "$T/state/flatpak-pending"
  touch "$T/fp_reboot"; sn "$T/fp-norun.sh" cmd_flatpak_sync
  expect "no runtimes (loaded: ${loaded:-no}): kept until the restart" test "$RC" = 0 -a -e "$T/state/flatpak-pending"
  expect "no runtimes (loaded: ${loaded:-no}): the service stays on until then" fp_service enable
  rm -f "$T/fp_reboot"; sn "$T/fp-norun.sh" cmd_flatpak_sync
  expect "no runtimes (loaded: ${loaded:-no}): ... and is off afterwards" fp_service disable
  expect "no runtimes (loaded: ${loaded:-no}): cleared after the restart" test "$RC" = 0 -a ! -e "$T/state/flatpak-pending"
  expect "no runtimes (loaded: ${loaded:-no}): nothing installed or removed" bash -c '! grep -qE " (un)?install " "$1"' _ "$T/fp_calls"
done
# With runtimes and no loaded driver the work isn't done: keep the request.
fp_reset; rm -f "$T/nvidia_version"; echo 625.10.01 > "$T/state/flatpak-pending"
sn "$T/fp-norun.sh" cmd_flatpak_sync
expect "driver not loaded, runtimes installed: request kept" test "$RC" = 0 -a -e "$T/state/flatpak-pending"
expect "... and the service isn't turned off" fp_service ""
# Coming from nouveau: apps, but no NVIDIA runtime yet. What's needed comes from the apps.
GLX="org.freedesktop.Platform"
fp_app() {  # DIR ID RUNTIME [GL32]
  mkdir -p "$1/app/$2/x86_64/stable/active"; ln -sfn x86_64/stable "$1/app/$2/current"
  { printf '[Application]\nname=%s\nruntime=%s\n\n[Context]\nshared=ipc;\n' "$2" "$3"
    if [[ -n ${4:-} ]]; then printf '\n[Extension %s.GL32]\ndirectory=lib/i386-linux-gnu/GL\nversion=1.4\n' "$GLX"; fi; } > "$1/app/$2/current/active/metadata"
}
fp_rt() {  # DIR ID/ARCH/BRANCH VERSIONS
  mkdir -p "$1/runtime/$2/active"
  printf '[Runtime]\nname=x\n\n[Extension %s.GL]\nversions = %s\nversion = 1.4\ndirectory = lib/GL\n\n[Extension %s.Locale]\nversion = 9.9\n' "$GLX" "$3" "$GLX" > "$1/runtime/$2/active/metadata"
}
fp_fresh() { fp_reset; NO_RT; rm -f "$T/nvidia_version" "$T/fp_reboot"; fp_rt "$T/fpsys" "$GLX/x86_64/26.08" "26.08;26.08-extra;1.4"; }
fp_fresh; fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; fp_app "$T/fpsys" com.heroic "$GLX/x86_64/26.08" gl32
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "apps but no NVIDIA runtimes, driver not loaded: GL and GL32 installed, branch 1.4" eval '[[ $RC == 0 && $(grep "nvidia-625" "$T/fp/system" | cut -f1,2 | LC_ALL=C sort | tr "\t\n" "  ") == "$GLX.GL.nvidia-625-10-01 1.4 $GLX.GL32.nvidia-625-10-01 1.4 " ]]'
expect "... and only then 'in step'" grep -q "in step with the NVIDIA driver (625.10.01)" <<<"$OUT"
fp_fresh; fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "no 32-bit app: only GL" eval '[[ $RC == 0 ]] && grep -q "GL.nvidia-625" "$T/fp/system" && ! grep -q GL32 "$T/fp/system"'
# Apps on two runtimes lead to the same NVIDIA one (on a real PC: "already installed" right after installing it).
fp_fresh; fp_rt "$T/fpsys" "$GLX/x86_64/25.08" "25.08;25.08-extra;1.4"
fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; fp_app "$T/fpsys" com.old "$GLX/x86_64/25.08"
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "two runtimes need the same one: installed once, never 'already'" eval '[[ $RC == 0 && $(grep -c " install " "$T/fp_calls") == 1 && $(grep -c "nvidia-625-10-01 installed" <<<"$OUT") == 1 && $OUT != *"already installed"* ]]'
sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "the next run: already installed, said once" test "$(grep -c "is already installed" <<<"$OUT")" = 1
fp_fresh; fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; echo 625.10.01 > "$T/nvidia_version"
sn "$T/fp-fin.sh" cmd_flatpak_sync
expect "after the restart, runtimes still missing: finish installs them" eval '[[ $RC == 0 && $OUT == *"in step"* ]] && grep -q "GL.nvidia-625" "$T/fp/system"'
for why in fp_offline fp_install_fails; do
  fp_fresh; fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; : > "$T/$why"; echo 625.10.01 > "$T/state/flatpak-pending"
  echo 625.10.01 > "$T/nvidia_version"; sn "$T/fp-fin.sh" cmd_flatpak_sync
  expect "$why: exit 1, the request and the service stay, never 'in step'" eval '! grep -q disable "$T/fp_units" && [[ $RC == 1 && -e $T/state/flatpak-pending && $OUT$ERR != *"in step"* && $ERR == *"still missing"* ]]'
done
fp_fresh; sn "$T/fp-prep.sh" cmd_flatpak_sync
expect "no apps: says so, never 'in step'" eval '[[ $RC == 0 && $OUT == *"No Flatpak app here needs"* && $OUT != *"in step"* ]]'
# "Fix now" while nouveau is loaded: the version of the installed package.
printf 'source "$SN_T/fp.sh"\ninstalled_kmod_info() { INST_DRIVER=625.10.01; }\n' > "$T/fp-inst.sh"
fp_fresh; fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; sn "$T/fp-inst.sh" cmd_flatpak_sync
expect "driver installed but not loaded: the package's version is used" grep -q "GL.nvidia-625-10-01" "$T/fp/system"
# A user's own app: from the system's runtimes if they're there, else their own installation.
fp_fresh; fp_app "$T/home/alice/.local/share/flatpak" com.own "$GLX/x86_64/26.08"; mkdir -p "$T/home/bob"
fp_userhome='user_home() { echo "$SN_T/home/$1"; }'; printf 'source "$SN_T/fp-root-prep.sh"\n%s\n' "$fp_userhome" > "$T/fp-own.sh"
sn "$T/fp-own.sh" cmd_flatpak_sync
expect "only a user's own app: installed for that user" eval '[[ $RC == 0 ]] && grep -q "GL.nvidia-625" "$T/fp/user-alice" && ! grep -q nvidia-625 "$T/fp/system"'
fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; rm -f "$T/fp/user-alice"; sn "$T/fp-own.sh" cmd_flatpak_sync
expect "the system has it too: not downloaded twice" eval '[[ $RC == 0 && ! -e $T/fp/user-alice ]] && grep -q "GL.nvidia-625" "$T/fp/system"'
printf 'source "$SN_T/fp.sh"\nshow() { fp_check; echo "$FP_CHECK|$FP_CHECK_MSG"; }\n' > "$T/fp-check.sh"
fp_fresh; fp_app "$T/fpsys" com.rec.Order "$GLX/x86_64/26.08"; echo 625.10.01 > "$T/nvidia_version"
sn "$T/fp-check.sh" show
expect "check: apps without the runtime warn" bash -c '[[ $1 == warn\|*GL.nvidia-625-10-01* ]]' _ "$OUT"
sn "$T/fp.sh" fp_runtime_available 625.10.01; expect "check-update: looked up for the apps too" test "$OUT" = true
rm -rf "${T:?}/fpsys" "${T:?}/nvidia_version"

# At startup the daily check may hold the lock: wait for it.
expect "flatpak-sync and adopt wait for a running check" bash -c '
  grep -A2 "need_root flatpak-sync" "$1" | grep -q "wait_for_lock" && grep -A3 "need_root adopt" "$1" | grep -q "wait_for_lock"' _ "$SCRIPT"

# check and check-update helpers.
fp_reset; echo 620.85.02 > "$T/nvidia_version"
printf 'source "$SN_T/fp.sh"\nshow() { fp_check; echo "$FP_CHECK|$FP_CHECK_MSG"; }\n' > "$T/fp-check.sh"
sn "$T/fp-check.sh" show
expect "check: matching runtime passes" bash -c '[[ $1 == pass\|* ]]' _ "$OUT"
echo 625.10.01 > "$T/nvidia_version"
sn "$T/fp-check.sh" show
expect "check: mismatch warns" bash -c '[[ $1 == warn\|*nvidia-625-10-01* ]]' _ "$OUT"
rm -f "$T/have_flatpak"
sn "$T/fp-check.sh" show
expect "check: no Flatpak is not a problem" bash -c '[[ $1 == none\|* ]]' _ "$OUT"
fp_reset
sn "$T/fp.sh" fp_runtime_available 625.10.01;  expect "available on Flathub: true" test "$OUT" = true
sn "$T/fp.sh" fp_runtime_available 630.1.1;    expect "not on Flathub: false" test "$OUT" = false
: > "$T/fp_offline"
sn "$T/fp.sh" fp_runtime_available 625.10.01;  expect "offline: unknown" test "$OUT" = ""
rm -f "$T/have_flatpak"

# ---------------------------------------------------------------------------
echo "# nvidia-flatpak-sync: adopt and remove"
mkdir -p "$T/old/actions.d"
adopt_reset enabled
printf 'post_transaction:kmod-nvidia*:in::/usr/local/bin/nvidia-flatpak-sync.sh\n' > "$T/old/actions.d/nvidia-flatpak-sync.actions"
cp "$T/old/actions.d/nvidia-flatpak-sync.actions" "$T/actions.orig"
touch "$T/old_fsvc" "$T/old_fsvc_on"
sn "$T/adopt.sh" adopt
expect "adopt (nvidia-flatpak-sync): exit 0" test "$RC" = 0
expect "adopt: its boot service disabled" grep -qx 'systemctl disable nvidia-flatpak-sync.service' "$T/systemctl_calls"
expect "adopt: its dnf hook moved aside" test ! -e "$T/old/actions.d/nvidia-flatpak-sync.actions" -a -e "$T/state/nvidia-flatpak-sync.actions.bak"
expect "adopt: nv-guardian protected from removal" grep -qx 'nv-guardian' "$T/protected.d/nv-guardian.conf"

adopt_reset enabled; rm -rf "$T/protected.d"
cp "$T/actions.orig" "$T/old/actions.d/nvidia-flatpak-sync.actions"
sn "$T/adopt-fail.sh" adopt
expect "adopt rollback: exit 1" test "$RC" = 1
expect "adopt rollback: dnf hook back byte for byte" cmp -s "$T/old/actions.d/nvidia-flatpak-sync.actions" "$T/actions.orig"
expect "adopt rollback: boot service back on" grep -qx 'systemctl enable nvidia-flatpak-sync.service' "$T/systemctl_calls"
expect "adopt rollback: no protection file left" test ! -e "$T/protected.d/nv-guardian.conf"
rm -f "$T/old_fsvc" "$T/old_fsvc_on"

nfs_reset() {
  rm -rf "${T:?}/old" "${T:?}/state" "${T:?}/systemctl_calls" "${T:?}/reload_fails" "${T:?}/old_timer_on"
  mkdir -p "$T/old/units" "$T/old/bin" "$T/old/log" "$T/old/actions.d" "$T/state"
  printf '[Service]\nExecStart=/usr/local/bin/nvidia-flatpak-sync.sh\n' > "$T/old/units/nvidia-flatpak-sync.service"
  printf '#!/bin/bash\n# nvidia-flatpak-sync.sh\n' > "$T/old/bin/nvidia-flatpak-sync.sh"
  echo "log" > "$T/old/log/nvidia-flatpak-sync.log"
  echo "KVER=x" > "$T/state/state"
  echo "[hook]" > "$T/state/nvidia-flatpak-sync.actions.bak"
}
nfs_reset
sn "$T/rm-old.sh" remove-nvidia-flatpak-sync --yes --dry-run
expect "remove nvidia-flatpak-sync --dry-run: ends with 'would be removed'" bash -c '[[ $(tail -n1 <<<"$1") == *"nvidia-flatpak-sync would be removed" ]]' _ "$OUT"
expect "remove nvidia-flatpak-sync --dry-run: nothing removed" test -e "$T/old/bin/nvidia-flatpak-sync.sh"
sn "$T/rm-old.sh" remove-nvidia-flatpak-sync --yes
expect "remove nvidia-flatpak-sync: exit 0" test "$RC" = 0
expect "remove nvidia-flatpak-sync: script, service and log gone" test ! -e "$T/old/bin/nvidia-flatpak-sync.sh" -a ! -e "$T/old/units/nvidia-flatpak-sync.service" -a ! -e "$T/old/log/nvidia-flatpak-sync.log"
expect "remove nvidia-flatpak-sync: dnf hook backup kept" test -e "$T/state/nvidia-flatpak-sync.actions.bak"
nfs_reset; echo "[hook]" > "$T/old/actions.d/nvidia-flatpak-sync.actions"
sn "$T/rm-old.sh" remove-nvidia-flatpak-sync --yes
expect "remove nvidia-flatpak-sync before adopt: refused" test "$RC" = 1 -a -e "$T/old/bin/nvidia-flatpak-sync.sh"

# ---------------------------------------------------------------------------
echo "# remove-fortnite-on-linux: its data folder, and --dry-run wording"
cat >> "$T/rm-old.sh" <<'EOF'
owner_uid() { echo "${SN_OWNER:-0}"; }
EOF
old_reset; mkdir -p "$T/old/fortnite-data/sub"; echo x > "$T/old/fortnite-data/sub/f"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes --dry-run
expect "remove --dry-run: ends with 'would be removed'" bash -c '[[ $(tail -n1 <<<"$1") == *"fortnite-on-linux would be removed" ]]' _ "$OUT"
expect "remove --dry-run: never says 'fortnite-on-linux removed'" bash -c '! grep -q "fortnite-on-linux removed" <<<"$1"' _ "$OUT"
expect "remove --dry-run: data folder still there" test -e "$T/old/fortnite-data/sub/f"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: data folder removed" test ! -e "$T/old/fortnite-data"
expect "remove: data folder listed as removed" grep -q "removed: $T/old/fortnite-data/" <<<"$OUT"
old_reset; rm -f "$T/old/sbin/fortnite-on-linux" "$T/old/units/"fortnite*; mkdir -p "$T/old/fortnite-data"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: data folder alone (script already gone) is still removed" test "$RC" = 0 -a ! -e "$T/old/fortnite-data"
old_reset; mkdir -p "$T/old/fortnite-data"
SN_OWNER=1000 sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: data folder not owned by root: refused, nothing removed" test "$RC" = 1 -a -e "$T/old/sbin/fortnite-on-linux" -a -d "$T/old/fortnite-data"
old_reset; mkdir -p "$T/elsewhere"; ln -s "$T/elsewhere" "$T/old/fortnite-data"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: a linked data folder: refused" test "$RC" = 1 -a -d "$T/elsewhere"
old_reset; mkdir -p "$T/old/fortnite-data"; echo x > "$T/old/fortnite-data/f"; touch "$T/reload_fails"
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove: rollback puts the data folder back" test -e "$T/old/fortnite-data/f"
old_reset
sn "$T/rm-old.sh" remove-fortnite-on-linux --yes; sn "$T/rm-old.sh" remove-fortnite-on-linux --yes
expect "remove again: no 'removed' claim when nothing was there" bash -c '! grep -q "fortnite-on-linux removed" <<<"$1"' _ "$OUT"

# ---------------------------------------------------------------------------
echo "# restore-preview: what else goes with the driver (a dnf dry run)"
cat > "$T/preview.sh" <<'EOF'
source "$SN_T/common.sh"
is_root() { return 1; }
rpm() {
  if [[ $1 == -qa ]]; then
    [[ ! -e $SN_T/pv/rpm_broken ]] || return 1
    [[ -e $SN_T/pv/no_driver ]] || printf '%s\n' kmod-nvidia libnvidia-container1 libnvidia-ml nvidia-driver
    return 0
  fi
  if [[ ${*: -1} == cuda-tools ]]; then printf 'CUDA "tools"\nCUDA "tools"\n'; else echo "About ${*: -1}"; fi
}
# Writes the plan as dnf5 does with --store.
dnf() {
  local a d="" names=() n sep=""
  echo "dnf $*" >> "$SN_T/calls"
  [[ ! -e $SN_T/pv/dnf_broken ]] || { echo "dnf says no"; return 1; }
  for a in "$@"; do case $a in --store=*) d=${a#--store=} ;; esac; done
  [[ -n $d ]] || return 1
  names=(cuda-tools-1:13.0-2.fc45.x86_64 cuda-tools-1:13.0-2.fc45.i686 kmod-nvidia-1-1.x86_64 nvidia-driver-3:620.85.02-1.fc45.x86_64)
  if [[ " $* " == *" libnvidia-ml "* ]]; then names+=(libnvidia-ml-3:620.85.02-1.fc45.x86_64 gpu-monitor-2-1.noarch); fi
  if [[ " $* " == *" libnvidia-container1 "* ]]; then names+=(libnvidia-container1-1.18-1.x86_64 nvidia-container-toolkit-1.18-1.x86_64); fi
  mkdir -p "$d"
  { printf '{\n  "rpms":[\n'
    for n in "${names[@]}"; do
      printf '%s    {\n      "nevra":"%s",\n      "action":"Remove",\n      "reason":"Dependency",\n      "repo_id":"@System"\n    }' "$sep" "$n"; sep=$',\n'
    done
    printf '\n  ],\n  "version":"1.0"\n}'; } > "$d/transaction.json"
}
EOF
pv_reset() { rm -rf "${T:?}/pv" "${T:?}/calls"; mkdir -p "$T/pv"; : > "$T/calls"; }
pv_names() { jq -r "[.$1[].name] | join(\" \")" <<<"$OUT"; }
pv_reset; sn "$T/preview.sh" restore-preview --to nouveau --json
expect "preview nouveau: works without root" test "$RC" = 0 -a "$(jqv .ok)" = true -a "$(jqv .to)" = nouveau
expect "preview nouveau: dependent packages and container tools, not the driver" test "$(pv_names removed)" = "cuda-tools gpu-monitor libnvidia-container1 nvidia-container-toolkit"
expect "preview nouveau: summary from rpm, once" test "$(jqv '.removed[0].summary')" = 'CUDA "tools"'
expect "preview nouveau: nothing uncertain" test "$(jqv '.may_be_removed | length')" = 0
expect "preview: same packages as restore" grep -q 'remove -y --noautoremove --store=[^ ]* kmod-nvidia libnvidia-container1 libnvidia-ml nvidia-driver$' "$T/calls"
expect "preview: dnf doesn't need its own state files, which users can't always read" grep -q -- '--setopt=system_state_dir=[^ ]*/state remove ' "$T/calls"
expect "preview: every dnf call only stores the plan" bash -c '! grep -v -- " --store=" "$1"' _ "$T/calls"
pv_reset; sn "$T/preview.sh" restore-preview --json
expect "preview rpmfusion: what needs the driver may go, container tools stay" test "$RC" = 0 -a "$(jqv .to)" = rpmfusion -a "$(pv_names may_be_removed)" = "cuda-tools gpu-monitor"
expect "preview rpmfusion: nothing else is certain" test "$(jqv '.removed | length')" = 0
expect "preview rpmfusion: every dnf call only stores the plan" bash -c 'test "$(wc -l < "$1")" = 1 && ! grep -v -- " --store=" "$1"' _ "$T/calls"
sn "$T/preview.sh" restore-preview --to nouveau
expect "preview as text" grep -q 'nvidia-container-toolkit' <<<"$OUT"
pv_reset; : > "$T/pv/no_driver"; sn "$T/preview.sh" restore-preview --to nouveau --json
expect "preview without a driver: nothing to remove, dnf not asked" test "$RC" = 0 -a "$(jqv '.ok, (.removed | length)' | tr '\n' ' ')" = "true 0 " -a ! -s "$T/calls"
for broken in dnf_broken rpm_broken; do
  pv_reset; : > "$T/pv/$broken"; sn "$T/preview.sh" restore-preview --to nouveau --json
  expect "preview, $broken: says it doesn't know" test "$RC" = 1 -a "$(jqv .ok)" = false -a "$(jqv '.error != null')" = true
done
sn "$T/preview.sh" restore-preview --to nowhere --json
expect "preview --to something else: usage error" test "$RC" = 2

echo "# restore --to nouveau, protection, remove-key, purge"
cat > "$T/nouveau.sh" <<'EOF'
source "$SN_T/common.sh"
rpm() {
  if [[ $1 == -qa ]]; then
    [[ " $* " != *NEVRA* ]] || echo bash-5.3-1.fc45.x86_64
    [[ -e $SN_T/no_pkgs ]] || printf '%s\n' kmod-nvidia-7.3.6-300.fc45.x86_64 nvidia-driver nvidia-driver-libs nvidia-kmod-common
    return 0
  fi
  if [[ $1 == -q && $2 == --qf ]]; then shift 3; printf '%s\n' "$@"; return 0; fi
  return 1
}
dnf() {
  echo "dnf $*" >> "$SN_T/calls"
  if [[ " $* " == *" --setopt=tsflags=test "* ]]; then [[ ! -e $SN_T/test_fails ]]; return; fi
  excludes_installed && echo "held during the removal" >> "$SN_T/calls"
  [[ ! -e $SN_T/remove_fails ]] || return 1
  : > "$SN_T/no_pkgs"
}
grubby() { if [[ $1 == --default-kernel ]]; then echo /boot/vmlinuz-7.3.6-300.fc45.x86_64; else echo "grubby $*" >> "$SN_T/calls"; fi; }
dracut() { echo "dracut $*" >> "$SN_T/calls"; [[ ! -e $SN_T/dracut_fails ]]; }
modprobe() { :; }
mokutil() {
  case $1 in
    --generate-hash) local p; IFS= read -r p; openssl passwd -6 -stdin <<<"$p" ;;
    # As the real mokutil: exit 1 when the key IS enrolled, 0 when it isn't.
    --test-key) if [[ -e $SN_T/ub_enrolled ]]; then echo "$2 is already enrolled"; return 1; fi; echo "$2 is not enrolled" ;;
    --list-enrolled) if [[ -e $SN_T/ub_enrolled ]]; then echo "  Subject: O=Universal Blue, OU=kernel signing, CN=ublue kernel"; fi ;;
    --list-new) ;;
    --list-delete) if [[ -e $SN_T/del_pending ]]; then echo "  Subject: O=Universal Blue"; fi ;;
    *) echo "mokutil $*" >> "$SN_T/calls" ;;
  esac
}
systemctl() { echo "systemctl $*" >> "$SN_T/calls"; return 0; }
read_cmdline() { echo "BOOT_IMAGE=x rd.driver.blacklist=nouveau modprobe.blacklist=nouveau quiet"; }
have_efi() { return 0; }
fetch_key() { mkdir -p "$KEY_DIR"; : > "$KEY_PATH"; }
installed_kmod_info() { INST_DRIVER="" INST_KERNEL="" INST_SIGNER=""; }
EOF
nouveau_reset() {
  rm -rf "${T:?}/calls" "${T:?}/state" "${T:?}/protected.d" "${T:?}/no_pkgs" "${T:?}/ub_enrolled" \
         "${T:?}/test_fails" "${T:?}/remove_fails" "${T:?}/dracut_fails"
  mkdir -p "$M/lib-modules/7.3.6-300.fc45.x86_64"; : > "$M/lib-modules/7.3.6-300.fc45.x86_64/nouveau.ko.xz"
  mkdir -p "$T/state" "$T/protected.d"
  echo nv-guardian > "$T/protected.d/nv-guardian.conf"
  printf 'GRUB_TIMEOUT=5\nGRUB_CMDLINE_LINUX="rhgb quiet rd.driver.blacklist=nouveau modprobe.blacklist=nouveau nvidia-drm.modeset=1"\nGRUB_DISABLE_RECOVERY="true"\n' > "$T/grub"
  printf 'root=UUID=abc ro rd.driver.blacklist=nouveau rhgb quiet\n' > "$T/kernel_cmdline"
  printf '[main]\ngpgcheck=True\n' > "$T/dnf.conf"
  echo "KVER=x" > "$T/state/state"
}
nouveau_reset
sn "$T/nouveau.sh" restore --to nouveau
expect "restore --to nouveau without --yes and no terminal: refused" test "$RC" = 1 -a -e "$T/protected.d/nv-guardian.conf"
sn "$T/nouveau.sh" restore --to nowhere --yes
expect "restore --to something else: usage error" test "$RC" = 2
sn "$T/nouveau.sh" restore --to nouveau --yes
expect "nouveau: exit 0" test "$RC" = 0
expect "nouveau: every installed NVIDIA package removed" grep -q 'dnf --setopt=disable_excludes=\* remove -y --noautoremove kmod-nvidia-7.3.6-300.fc45.x86_64 nvidia-driver nvidia-driver-libs nvidia-kmod-common' "$T/calls"
expect "nouveau: blacklist arguments removed from boot entries" grep -q 'grubby --update-kernel=ALL --remove-args=rd.driver.blacklist=nouveau,nova-core rd.driver.blacklist=nouveau modprobe.blacklist=nouveau' "$T/calls"
expect "nouveau: /etc/default/grub keeps everything else" test "$(cat "$T/grub")" = $'GRUB_TIMEOUT=5\nGRUB_CMDLINE_LINUX="rhgb quiet nvidia-drm.modeset=1"\nGRUB_DISABLE_RECOVERY="true"'
expect "nouveau: /etc/kernel/cmdline keeps everything else" test "$(cat "$T/kernel_cmdline")" = 'root=UUID=abc ro rhgb quiet'
expect "nouveau: startup images rebuilt" grep -q 'dracut --force --regenerate-all' "$T/calls"
expect "nouveau: protection removed after the restore" test ! -e "$T/protected.d/nv-guardian.conf"
expect "nouveau: state forgotten" test ! -e "$T/state/state"
expect "nouveau: rpm's test run comes before the removal" eval '[[ $(grep -m1 "^dnf" "$T/calls") == *tsflags=test* ]]'
# The user's own arguments stay (release 15 took out modprobe.blacklist=nova_core).
OWN="modprobe.blacklist=nova_core rd.driver.blacklist=nova_core nvidia-drm.fbdev=1"
nouveau_reset
printf 'GRUB_CMDLINE_LINUX="quiet %s rd.driver.blacklist=nouveau,nova-core"\n' "$OWN" > "$T/grub"
printf 'ro %s rd.driver.blacklist=nouveau,nova-core modprobe.blacklist=nouveau\n' "$OWN" > "$T/kernel_cmdline"
sn "$T/nouveau.sh" restore --to nouveau --yes
expect "nouveau: the user's own arguments stay in the files" test "$RC:$(cat "$T/grub" "$T/kernel_cmdline")" = "0:GRUB_CMDLINE_LINUX=\"quiet $OWN\""$'\n'"ro $OWN"
expect "nouveau: ... and in the boot entries" eval '! grep -- "--remove-args" "$T/calls" | tr " =" "\n\n" | grep -qxE "nova_core|nvidia-drm.modeset|nvidia-drm.fbdev"'
expect "nouveau: every argument that blocks nouveau goes" eval 'grep -- "--remove-args" "$T/calls" | grep -q "rd.driver.blacklist=nouveau,nova-core .*modprobe.blacklist=nouveau,nova_core"'
expect "nouveau: says what it kept" grep -qF "didn't add it: modprobe.blacklist=nova_core" <<<"$OUT"
# The hold and the driver stay until nouveau is known to work.
nv_held() { nouveau_reset; sn "$T/hold.sh"; grep -q '>>> nv-guardian managed' "$T/dnf.conf"; }
printf 'source "$SN_T/common.sh"\nmain() { write_excludes; }\n' > "$T/hold.sh"
expect "(the hold is set for the next tests)" nv_held
sn "$T/nouveau.sh" restore --to nouveau --yes
expect "nouveau: the hold is only released at the end" eval '[[ $RC = 0 ]] && grep -q "held during" "$T/calls" && ! grep -q ">>> nv-guardian-cli" "$T/dnf.conf"'
nv_kept() { grep -q '>>> nv-guardian managed' "$T/dnf.conf" && [[ -e $T/protected.d/nv-guardian.conf && -e $T/state/state ]]; }
nv_held; rm -f "${M:?}/lib-modules/7.3.6-300.fc45.x86_64/nouveau.ko.xz"; sn "$T/nouveau.sh" restore --to nouveau --yes
expect "kernel without nouveau: exit 47, nothing touched" eval '[[ $RC = 47 && ! -e $T/calls ]] && nv_kept'
nv_held; : > "$T/test_fails"; sn "$T/nouveau.sh" restore --to nouveau --yes
expect "nouveau, test run fails: exit 47, nothing changed" eval '[[ $RC = 47 && $(wc -l < "$T/calls") = 1 ]] && nv_kept'
nv_held; : > "$T/remove_fails"; sn "$T/nouveau.sh" restore --to nouveau --yes
expect "nouveau, nothing could be removed: exit 48, hold stays" eval '[[ $RC = 48 ]] && nv_kept && ! grep -q grubby "$T/calls"'
nv_held; : > "$T/dracut_fails"; sn "$T/nouveau.sh" restore --to nouveau --yes --progress
expect "nouveau, no startup image: exit 44, hold stays, says how it is" eval '[[ $RC = 44 && $OUT == *"@@LEFT 4 of the 4 packages"* && $OUT == *"@@LEFT Updates for the kernel and the driver are still on hold."* ]] && nv_kept'
rm -f "${T:?}/dracut_fails"; sn "$T/nouveau.sh" restore --to nouveau --yes
expect "nouveau: a second run finishes it" eval '[[ $RC = 0 ]] && ! nv_kept'
# dracut copies this start's rd.driver.blacklist to /run, where modprobe -c finds it.
cat > "$T/blockers.sh" <<'EOF'
source "$SN_T/nouveau.sh"
BOOT_DIR="$SN_T/bl/boot" MODPROBE_DIRS=("$SN_T/bl/etc" "$SN_T/bl/usr")
modprobe() { printf 'blacklist nouveau\nblacklist nova_core\n'; }
# The driver's file goes with its package: only a check after that is right.
dnf() { echo "dnf $*" >> "$SN_T/calls"; [[ " $* " == *tsflags=test* ]] || rm -f "${SN_T:?}/bl/usr/nvidia.conf"; }
dracut() { echo "dracut $*" >> "$SN_T/calls"; rm -f "$SN_T/bl/stale"; }
rpm() {
  case "$*" in
    -qa*|"-q --qf"*) echo nvidia-kmod-common ;;
    "-qf "*/other.conf) echo some-package ;;
    *) echo "file is not owned by any package"; return 1 ;;
  esac
}
lsinitrd() {
  [[ ! -e $SN_T/bl/unreadable ]] || return 1
  if [[ $1 == -f ]]; then
    if [[ -e $SN_T/bl/stale || -e $SN_T/bl/inimage ]]; then echo "blacklist nouveau"; else echo "# nothing"; fi
    return 0
  fi
  echo "-rw-r--r-- 1 root root 20 Jan 1 1970 usr/lib/modprobe.d/x.conf"
  if [[ -e $SN_T/bl/inimage ]]; then echo "-rw-r--r-- 1 root root 9 Jan 1 1970 usr/lib/modules/k/extra/nvidia.ko.xz"; fi
}
EOF
bl_reset() {
  nouveau_reset; rm -rf "${T:?}/bl"; mkdir -p "$T/bl/boot" "$T/bl/etc" "$T/bl/usr"
  echo "blacklist nouveau" > "$T/bl/usr/nvidia.conf"; : > "$T/bl/stale"
  : > "$T/bl/boot/initramfs-k.img"; : > "$T/bl/boot/initramfs-0-rescue-abc.img"
}
bl_reset; sn "$T/blockers.sh" restore --to nouveau --yes
expect "nouveau: no false warning from the current start" eval '[[ $RC = 0 && $OUT$ERR != *"may not start"* && $OUT == *"checked: no module settings"* ]]'
bl_reset; echo " blacklist nova-core # x" > "$T/bl/usr/other.conf"; echo "blacklist nouveau" > "$T/bl/etc/mine.conf"
sn "$T/blockers.sh" restore --to nouveau --yes
expect "nouveau really blocked: names the file and its package" grep -qF "$T/bl/usr/other.conf (from the package some-package)" <<<"$ERR"
expect "nouveau really blocked: names a file without a package" grep -qF "$T/bl/etc/mine.conf (not from any package)" <<<"$ERR"
bl_reset; : > "$T/bl/inimage"; sn "$T/blockers.sh" restore --to nouveau --yes
expect "nouveau blocked in a startup image: says which file" grep -qF "usr/lib/modprobe.d/x.conf, in the startup image $T/bl/boot/initramfs-k.img" <<<"$ERR"
expect "NVIDIA files in a startup image are reported" grep -qF "NVIDIA driver files in the startup image $T/bl/boot/initramfs-k.img" <<<"$ERR"
bl_reset; : > "$T/bl/unreadable"; sn "$T/blockers.sh" restore --to nouveau --yes
expect "startup image that can't be read: never called fine" grep -qF "initramfs-k.img (couldn't be checked)" <<<"$ERR"

nouveau_reset
cat > "$T/rf-fail.sh" <<'EOF'
source "$SN_T/nouveau.sh"
dnf() { if [[ $1 == repolist ]]; then return 0; fi; echo "dnf $*" >> "$SN_T/calls"; }
EOF
sn "$T/rf-fail.sh" restore --yes
expect "restore to RPM Fusion fails (repo off): protection stays" test "$RC" = 1 -a -e "$T/protected.d/nv-guardian.conf"

nouveau_reset; : > "$T/ub_enrolled"
printf 'source "$SN_T/nouveau.sh"\ninstalled_kmod_info() { INST_DRIVER=620.85.02 INST_KERNEL=k INST_SIGNER="ublue kernel"; }\n' > "$T/rk-ub.sh"
SN_STDIN="$T/pw" sn "$T/rk-ub.sh" remove-key --password-stdin --yes
expect "remove-key while the signed driver is installed: refused" test "$RC" = 1
SN_STDIN="$T/pw" sn "$T/nouveau.sh" remove-key --password-stdin --yes
expect "remove-key: exit 20 (restart to confirm)" test "$RC" = 20
expect "remove-key: queued with a hash file" grep -q -- 'mokutil --delete .* --hash-file ' "$T/calls"
expect "remove-key: password not on the command line" bash -c '! grep -qF "$1" "$2"' _ "$PW" "$T/calls"
expect "remove-key: request recorded" grep -q '^DELETE=' "$T/state/requests"
expect "remove-key: deletes with the certificate, still there" grep -q -- "mokutil --delete $T/pki/key.der" "$T/calls"
# A retry with a new password replaces the queued request.
: > "$T/del_pending"; : > "$T/calls"
SN_STDIN="$T/pw" sn "$T/nouveau.sh" remove-key --password-stdin --yes
expect "remove-key again: old request revoked first" test "$RC" = 20 -a "$(grep -m1 mokutil "$T/calls")" = "mokutil --revoke-delete"
rm -f "$T/del_pending"
# Enrolled, but our certificate copy is gone: still found (as status does), fetched again.
rm -rf "$T/pki"; : > "$T/calls"
SN_STDIN="$T/pw" sn "$T/nouveau.sh" remove-key --password-stdin --yes
expect "remove-key without the certificate copy: still queued" grep -q -- 'mokutil --delete' "$T/calls"
rm -f "$T/ub_enrolled"; : > "$T/calls"
SN_STDIN="$T/pw" sn "$T/nouveau.sh" remove-key --password-stdin --yes
expect "remove-key, not enrolled: nothing to do" test "$RC" = 0 -a -z "$(cat "$T/calls")"

echo "# mokutil --test-key exits 1 for yes"
cat > "$T/tk.sh" <<'EOF'
main() { "$@"; }
mokutil() { echo "$2 is $(cat "$SN_T/tk")"; return "$(cat "$SN_T/tkrc")"; }
EOF
mkdir -p "$T/pki"; : > "$T/pki/key.der"
echo "already enrolled" > "$T/tk"; echo 1 > "$T/tkrc"
sn "$T/tk.sh" key_enrolled; expect "enrolled key (exit 1): key_enrolled says yes" test "$RC" = 0
echo "already in the enrollment request" > "$T/tk"
sn "$T/tk.sh" key_pending;  expect "queued key (exit 1): key_pending says yes" test "$RC" = 0
sn "$T/tk.sh" key_enrolled; expect "queued key: not enrolled yet" test "$RC" = 1
echo "not enrolled" > "$T/tk"; echo 0 > "$T/tkrc"
sn "$T/tk.sh" key_enrolled; expect "key not enrolled (exit 0): key_enrolled says no" test "$RC" = 1

purge_reset() {
  nouveau_reset; rm -rf "$T/protected.d" "$T/units" "$T/libexec" "$T/polkit" "$T/self" "$T/pki"
  mkdir -p "$T/units" "$T/libexec/nv-guardian" "$T/polkit" "$T/self" "$T/pki"
  for u in nv-guardian-check.timer nv-guardian-check.service nv-guardian-flatpak.service; do echo "[Unit]" > "$T/units/$u"; done
  echo "[Unit]" > "$T/units/other.service"
  echo helper > "$T/libexec/nv-guardian/helper"; echo check > "$T/libexec/nv-guardian/check-helper"; echo policy > "$T/polkit/io.github.crowofthenorth.nvguardian.policy"
  echo script > "$T/self/nv-guardian-cli"
  echo "[x]" > "$T/state/80-fortnite-on-linux.repo.bak"
  echo "[hook]" > "$T/state/nvidia-flatpak-sync.actions.bak"
  printf '%s\n' lockdown=integrity iommu.passthrough=0 > "$T/state/kargs-added"
  printf 'GRUB_CMDLINE_LINUX="rhgb quiet intel_iommu=on lockdown=integrity iommu.passthrough=0"\n' > "$T/grub"
  rm -f "$T/overrides/80-fortnite-on-linux.repo"; rm -rf "$T/old"
}
cat > "$T/purge.sh" <<'EOF'
source "$SN_T/nouveau.sh"
rpm() { [[ $1 == -qa ]] && return 0; return 1; }
EOF
purge_reset; mkdir -p "$T/protected.d"; echo x > "$T/protected.d/nv-guardian.conf"
sn "$T/purge.sh" purge --yes
expect "purge before a finished restore: refused" test "$RC" = 1 -a -e "$T/state/state"
purge_reset; printf '[main]\n# >>> nv-guardian managed block (do not edit) >>>\nexcludepkgs=kernel\n# <<< nv-guardian managed block <<<\n' > "$T/dnf.conf"
sn "$T/purge.sh" purge --yes
expect "purge with the hold still in dnf.conf: refused" test "$RC" = 1 -a -e "$T/state/state"
purge_reset
sn "$T/purge.sh" purge --yes
expect "purge: exit 0" test "$RC" = 0
expect "purge: our units removed, others kept" test ! -e "$T/units/nv-guardian-check.timer" -a ! -e "$T/units/nv-guardian-flatpak.service" -a -e "$T/units/other.service"
expect "purge: both helpers and the polkit policy removed" test ! -e "$T/libexec/nv-guardian" -a ! -e "$T/polkit/io.github.crowofthenorth.nvguardian.policy"
expect "purge: state dir (with the old tools' backups) removed" test ! -e "$T/state"
expect "purge: key copy removed" test ! -e "$T/pki"
expect "purge: only the kernel arguments it added removed" test "$(cat "$T/grub")" = 'GRUB_CMDLINE_LINUX="rhgb quiet intel_iommu=on"'
expect "purge: the script itself removed last" test ! -e "$T/self/nv-guardian-cli"
expect "purge: lists what it removed" grep -q "removed: $T/units/nv-guardian-check.timer" <<<"$OUT"
# Like the real systemctl: "disable --now" with a unit that isn't installed turns the others
# off, but stops none. $T/sd has the installed units; .on = enabled, .active = running.
cat > "$T/sd.sh" <<'EOF'
systemctl() {
  local u now=0 missing=0 cmd=$1; shift
  if [[ ${1:-} == --now ]]; then now=1; shift; fi
  case $cmd in
    is-enabled) if [[ ! -e $SN_T/sd/$1 ]]; then echo not-found; return 4; fi
                if [[ -e $SN_T/sd/$1.on ]]; then echo enabled; else echo disabled; return 1; fi ;;
    disable|stop)
      for u in "$@"; do [[ -e $SN_T/sd/$u ]] || missing=1; [[ $cmd == stop ]] || rm -f "$SN_T/sd/$u.on"; done
      if (( missing )); then return 5; fi
      if (( now )) || [[ $cmd == stop ]]; then for u in "$@"; do rm -f "$SN_T/sd/$u.active"; done; fi ;;
  esac
}
EOF
printf 'source "$SN_T/nouveau.sh"\nsource "$SN_T/sd.sh"\n' > "$T/nouveau-sd.sh"
printf 'source "$SN_T/purge.sh"\nsource "$SN_T/sd.sh"\n' > "$T/purge-sd.sh"
sd_reset() {  # as the RPM installs it: no update timer. The check waits for the lock
  rm -rf "${T:?}/sd"; mkdir "$T/sd"
  touch "$T/sd/nv-guardian-check."{timer,timer.on,timer.active,service,service.active}
}
nouveau_reset; sd_reset; sn "$T/nouveau-sd.sh" restore --to nouveau --yes
expect "restore: the daily check is off and stopped, without an update timer" eval '[[ $RC = 0 ]] && ! compgen -G "$T/sd/*.on" && ! compgen -G "$T/sd/*.active"'
purge_reset; sd_reset; rm "$T/sd/nv-guardian-check.timer.on"; sn "$T/purge-sd.sh" purge --yes
expect "purge: a timer that's off but still running is stopped" eval '[[ $RC = 0 && ! -e $T/state ]] && ! compgen -G "$T/sd/*.active"'
purge_reset; mkdir -p "$T/old/actions.d"
sn "$T/purge.sh" purge --yes --put-back-old-tools
expect "purge --put-back-old-tools: fortnite-on-linux's override back" test "$(cat "$T/overrides/80-fortnite-on-linux.repo")" = "[x]"
expect "purge --put-back-old-tools: nvidia-flatpak-sync's hook back" test "$(cat "$T/old/actions.d/nvidia-flatpak-sync.actions")" = "[hook]"
sn - status --put-back-old-tools
expect "--put-back-old-tools only for purge" test "$RC" = 2

# ---------------------------------------------------------------------------
echo "# update: verified image, exact signed kernel, hold written last"
# A fake Fedora: $U/repos, $U/archive and $U/koji hold the kernel packages each
# source offers. A file's content says who signed it ("fedora", "nobody").
# $U/log records every command that would change the system.
U="$T/up"
UK=7.3.6-300.fc45.x86_64
cat > "$T/up.sh" <<'EOF'
source "$SN_T/common.sh"
U="$SN_T/up"
SN_NEG=0c5d0f470484ae2fc40a9b6597f3008993e8909b   # negativo17's key
SN_FED=4f50a6114cd5c6976a7f1179655a4b02f577861e   # Fedora's
WORK_BASE="$SN_T/tmp"
FEDORA_KEY_DIRS=("$U/keys")
FEDORA_ARCHIVE_BASE="https://archive.test"
KOJI_BASE="https://koji.test"
PROTECT_FILE="$U/protected.conf"
excludes_validate() { :; }
key_enrolled() { return 0; }
carry_kernel_args() { :; }
depmod() { :; }
dracut() {  # --force FILE KVER, or --force --kver KVER
  echo "dracut" >> "$U/log"; [[ ! -e $U/dracut-fails ]] || return 1
  if [[ -e $U/dracut-garbage ]]; then echo garbage > "$2"
  elif [[ $2 == --kver ]]; then echo "image $3" > "$BOOT_DIR/initramfs-$3.img"
  else echo "image $3 new" > "$2"; fi
  if [[ -e $U/cut-at-image ]]; then kill -KILL $$; kill -KILL "$BASHPID"; fi
}
lsinitrd() { local a b; read -r a b _ < "$1"; [[ $a == image ]] && echo "usr/lib/modules/$b/kernel/x.ko"; }
logger() { echo "$*" >> "$U/syslog"; }
lspci() { if [[ -e $U/gpu ]]; then echo "01:00.0 VGA compatible controller: NVIDIA"; fi; }
timeout() { shift 3; "$@"; }
plymouth() { [[ ! -e $U/no-splash ]] || return 1; echo "$*" >> "$U/splash"; [[ ! -e $U/splash-fails || $1 == --ping ]]; }
# Every place on its own disk. $U/df: "PLACE MB"; anything else has plenty.
df() {
  local place mb=90000 p m
  place=${!#}
  if [[ -s $U/df ]]; then read -r p m < "$U/df"; if [[ ${place##*/} == "$p" ]]; then mb=$m; fi; fi
  printf 'F 1M U A C M\n%s 9 9 %s 9%% %s\n' "dev:$place" "$mb" "$place"
}
systemctl() {
  case $1 in
    enable|disable) echo "$1 ${!#}" >> "$U/units"; [[ $1 != enable || ! -e $U/enable-fails ]] ;;
    is-enabled) echo not-found; return 1 ;;
  esac
}
modprobe() { :; }
uname() { case ${1:-} in -r) cat "$U/running" ;; -m) echo x86_64 ;; esac; }
grubby() {
  local e
  case $1 in
    --default-kernel) e=$(sed -n 's/^saved_entry=id-//p' "$BOOT_DIR/grub2/grubenv"); echo "$BOOT_DIR/vmlinuz-$e" ;;
    --info=ALL) for e in "$BOOT_DIR"/loader/entries/*.conf; do
                  e=${e##*/id-}; e=${e%.conf}
                  printf 'kernel="/boot/vmlinuz-%s"\nargs="%s"\n' "$e" "$(sed -n 's/^options //p' "$BOOT_DIR/loader/entries/id-$e.conf")"
                done ;;
    --info=*) e=${1##*/vmlinuz-}; [[ ! -e $BOOT_DIR/loader/entries/id-$e.conf ]] || echo "kernel=\"/boot/vmlinuz-$e\"" ;;
    --update-kernel=ALL) if [[ $2 == --remove-args=* ]]; then
                  echo "args off" >> "$U/log"
                  for e in ${2#*=}; do sed -i -E "s/ $e( |\$)/\\1/" "$BOOT_DIR"/loader/entries/*.conf; done
                fi ;;
    --set-default) echo "grubby $*" >> "$U/log"; sed -i "s/^saved_entry=.*/saved_entry=id-${2##*/vmlinuz-}/" "$BOOT_DIR/grub2/grubenv" ;;
    *) echo "grubby $*" >> "$U/log" ;;
  esac
}
grub2-editenv() {
  case $2 in
    list) cat "$1" ;;
    set) if grep -q "^${3%%=*}=" "$1"; then sed -i "s/^${3%%=*}=.*/$3/" "$1"; else echo "$3" >> "$1"; fi ;;
    unset) sed -i "/^$3=/d" "$1" ;;
  esac
}
kernel-install() { :; }
# What the driver's packages do to the boot settings, as seen in a VM: every
# entry's options are rebuilt, "nomodeset" is dropped, and uninstalling them
# takes out nothing but the one argument.
NK=7.3.6-300.fc45.x86_64
driver_scripts() {
  local f a="rd.driver.blacklist=nouveau,nova-core"
  for f in "$BOOT_DIR"/loader/entries/*.conf; do sed -i "s/^options .*/options ro $a my.arg=1/" "$f"; done
  echo "GRUB_CMDLINE_LINUX=\"$a my.arg=1\"" > "$GRUB_DEFAULTS"; echo "ro $a my.arg=1" > "$KERNEL_CMDLINE"
}
driver_unscripts() {
  sed -i 's/rd.driver.blacklist=nouveau,nova-core //' "$BOOT_DIR"/loader/entries/*.conf "$GRUB_DEFAULTS" "$KERNEL_CMDLINE"
}
kernel_scripts() {
  echo kernel > "$BOOT_DIR/vmlinuz-$NK"; echo hmac > "$BOOT_DIR/.vmlinuz-$NK.hmac"
  if [[ ! -e $U/no-kernel-image ]]; then echo "image $NK first" > "$BOOT_DIR/initramfs-$NK.img"; fi
  echo "options ro my.arg=1" > "$BOOT_DIR/loader/entries/id-$NK.conf"
  sed -i "s/^saved_entry=.*/saved_entry=id-$NK/" "$BOOT_DIR/grub2/grubenv"; chmod 600 "$BOOT_DIR/grub2/grubenv"
}
store_plan() {  # DIR, then "ACTION REPO NEVRA" lines on stdin: the file dnf5 --store writes
  mkdir -p "$1"
  jq -Rn '{rpms: [inputs | split(" ") | {nevra: .[2], action: .[0], reason: "User", repo_id: (if .[1] == "@System" then .[1] else "@stored_transaction(\(.[1]))" end), package_path: "./packages/x.rpm"}], version: "1.0"}' \
    | sed 's#/#\\/#g' > "$1/transaction.json"
}
driver_version() { if [[ -s $1 ]]; then echo 610.1; else echo 620.85.02; fi; }
modinfo() {
  case $2 in
    version) driver_version "$3" ;;
    vermagic) echo "$NK SMP preempt" ;;
    firmware) echo "nvidia/$(driver_version "$3")/gsp_ga10x.bin" ;;
    *) echo "ublue kernel" ;;
  esac
}
# What's in the packages. 610.1's module isn't empty, the new one's is.
module_files() {  # VERSION KVER
  local f; mkdir -p "$MODULES_DIR/$2"
  for f in nvidia nvidia-modeset nvidia-drm; do if [[ $1 == 610.1 ]]; then echo old; fi > "$MODULES_DIR/$2/$f.ko.xz"; done
}
no_module() { rm -f "${MODULES_DIR:?}/${1:?}"/nvidia*.ko.xz; }
libraries() {  # VERSION
  local f; mkdir -p "$LIB_DIR" "$FIRMWARE_DIR/nvidia/$1"; echo x > "$FIRMWARE_DIR/nvidia/$1/gsp_ga10x.bin.xz"
  for f in EGL_nvidia nvidia-glcore nvidia-eglcore nvidia-tls; do echo "v $1" > "$LIB_DIR/lib$f.so.$1"; done
  ln -sfn "libEGL_nvidia.so.$1" "$LIB_DIR/libEGL_nvidia.so.0"
  echo "v $1" > "$LIB_DIR/libGLX_nvidia.so.0"; ln -sfn libGLX_nvidia.so.0 "$LIB_DIR/libGLX_nvidia.so.$1"   # as negativo17 does it
}
no_libraries() { rm -rf "$LIB_DIR"/lib*".so.${1:?}" "${FIRMWARE_DIR:?}/nvidia/$1"; }
rpm2cpio() { :; }
cpio() { :; }
installed_kmod_info() {
  INST_DRIVER="" INST_KERNEL="" INST_SIGNER=""
  if [[ -e $U/working ]]; then INST_DRIVER=610.1 INST_KERNEL=$(cat "$U/working") INST_SIGNER="ublue kernel"; fi
}
skopeo() {
  local a=" $* "
  if [[ $a == *" inspect "* ]]; then
    [[ ! -e $U/offline ]] || { echo "dial tcp: no such host" >&2; return 1; }
    [[ ! -e $U/no-image ]] || { echo "manifest unknown" >&2; return 2; }
    if [[ $a == *"main-45-7.2.11-300.fc45"* || $a == *"@sha256:"* ]]; then   # the image of the installed driver
      [[ -e $U/old-image ]] || { echo "manifest unknown" >&2; return 2; }
      echo "sha256:$(printf 'd%.0s' {1..64})"; return 0
    fi
    if [[ $a == *ostree.linux* ]]; then echo 7.3.6-300.fc45.x86_64; else echo "sha256:$(printf 'c%.0s' {1..64})"; fi
    return 0
  fi
  # The copy must be checked against our own policy, and only that.
  if [[ $5 == --command-timeout ]]; then echo limited >> "$U/fetched"; set -- "${@:1:4}" "${@:7}"; fi
  [[ $1 == --policy && $3 == --registries.d && $5 == copy && $a != *insecure* ]] || { echo "copy without policy" >&2; return 1; }
  cp "$2" "$U/policy.json"; cp "$4"/*.yaml "$U/registries.yaml"; cp "$(dirname "$2")/cosign.pub" "$U/cosign.pub"
  [[ ! -e $U/bad-signature ]] || { echo "Source image rejected: cryptographic signature verification failed" >&2; return 1; }
  [[ ! -e $U/unsigned-image ]] || { echo "Source image rejected: A signature was required, but no signature exists" >&2; return 1; }
  if [[ $a == *"@sha256:dddd"* ]]; then
    [[ ! -e $U/old-image-unsigned ]] || { echo "Source image rejected: A signature was required, but no signature exists" >&2; return 1; }
    echo "old image" >> "$U/fetched"
  else echo "image" >> "$U/fetched"; fi
  local d=${!#}; d=${d#dir:}
  local l; l=$(sha256sum </dev/null | cut -d' ' -f1)
  mkdir -p "$d"; : > "$d/$l"
  [[ ! -e $U/bad-layer ]] || echo other > "$d/$l"
  printf '{"config": {"digest": "sha256:%s"},\n "layers": [{"digest": "sha256:%s"}]}' "$(printf 'e%.0s' {1..64})" "$l" > "$d/manifest.json"
}
pkg() { printf 'ub\n%s\n' "$(printf 'a%.0s' {1..64})" > "$1"; }   # line 2: its header's checksum
OLD_PKGS=(kmod-nvidia-7.2.11-300.fc45.x86_64-610.1-1.fc45.x86_64 nvidia-driver-610.1-1.fc45.x86_64)
old_rpms() { local p; for p in "${OLD_PKGS[@]}"; do pkg "$1/$p.rpm"; done; }
tar() {
  case $1 in
    -tf) echo rpms/ ;;
    -xf) if [[ $4 == */old || $4 == */again ]]; then
           mkdir -p "$4/rpms"; old_rpms "$4/rpms"
           if [[ -e $U/old-image-other ]]; then for p in "$4"/rpms/*; do echo other >> "$p"; done; fi
           return
         fi
         mkdir -p "$WORKDIR/rpms/kmods" "$WORKDIR/rpms/nvidia"
         pkg "$WORKDIR/rpms/kmods/kmod-nvidia-7.3.6-300.fc45.x86_64-620.85.02-2.fc45.x86_64.rpm"
         pkg "$WORKDIR/rpms/nvidia/nvidia-driver-620.85.02-1.fc45.x86_64.rpm" ;;
  esac
}
curl() {
  local url=${!#} out="" head=0 f have=0 left
  while (( $# )); do case $1 in -o) out=$2; shift ;; -sIL|-sI) head=1 ;; esac; shift; done
  if [[ $url == https://probe.test ]]; then [[ ! -e $U/no-net ]]; return; fi
  [[ ! -e $U/offline-fedora ]] || return 6
  case $url in
    https://archive.test/45/x86_64/*) f="$U/archive/${url##*/}" ;;
    https://koji.test/kernel/7.3.6/300.fc45/data/signed/f577861e/x86_64/*) f="$U/koji/${url##*/}" ;;
    https://negativo17.org/repos/RPM-GPG-KEY-slaanesh) [[ ! -e $U/no-negativo ]] || return 22; echo negativo17 > "$out"; printf 200; return 0 ;;
    *) echo "unexpected url $url" >> "$U/bad-urls"; return 22 ;;
  esac
  if (( head )); then if [[ -e $f ]]; then printf 200; else printf 404; fi; return 0; fi
  [[ -e $f ]] || { printf 404; return 22; }
  if [[ -s $out ]]; then
    have=$(stat -c %s "$out"); echo "${url##*/} from $have" >> "$U/resumed"
    [[ ! -e $U/no-resume ]] || { printf 200; return 33; }
  fi
  # $U/resets: so many times the connection breaks after 10 more bytes.
  left=$(cat "$U/resets" 2>/dev/null || echo 0)
  if (( left > 0 )); then
    echo $((left - 1)) > "$U/resets"; tail -c "+$((have + 1))" "$f" | head -c 10 >> "$out"
    echo "curl: (35) Recv failure: Connection reset by peer" >&2; printf 000; return 35
  fi
  echo "${url%%.test*}" >> "$U/fetched"
  tail -c "+$((have + 1))" "$f" >> "$out"; printf 200
}
rpmkeys() {
  if [[ $1 == --delete ]]; then  # the system's key store: $U/keystore
    echo "$2" >> "$U/deleted-keys"
    [[ ! -e $U/delete-fails ]] && grep -qxF "$2" "$U/keystore" || return 1
    sed -i "/^$2\$/d" "$U/keystore"; return 0
  fi
  if [[ " $* " == *" --nosignature --checksig "* ]]; then [[ $(head -n1 "${!#}") == ub ]]; return; fi
  if [[ " $* " == *" --import "* ]]; then return 0; fi
  [[ " $* " == *"_pkgverify_level all"* ]] || return 0
  [[ $(head -n1 "${!#}") == fedora ]]
}
rpm() {
  local f
  case " $* " in
    " -e --nodeps "*) echo "erase leftovers" >> "$U/log"; [[ ! -e $U/leftovers-stay ]] || return 1
             shift 2; for f in "$@"; do [[ $f == *kmod-nvidia* ]] || echo "unexpected: $f" >> "$U/log"; sed -i "/^$f\$/d" "$U/pkgs"; no_module 7.2.11-300.fc45.x86_64; done ;;
    " -e "*) echo "erase without scripts" >> "$U/log"; [[ ! -e $U/erase-fails ]] || return 1
             shift 3; for f in "$@"; do sed -i "/^$f\$/d" "$U/pkgs"; done; rm -f "$M/usr-modprobe.d/nvidia.conf" ;;
    " -qf "*) return 1 ;;
    " -U "*"--test "*) [[ ! -e $U/way-back-fails ]] ;;
    " -U "*)   # the safety copy goes back in
             echo "back $(printf '%s\n' "$@" | grep -c 'safety-copy/rpms/.*rpm$')" >> "$U/log"
             if [[ -e $U/cut-the-recovery ]]; then kill -KILL $$; kill -KILL "$BASHPID"; fi
             [[ ! -e $U/back-fails ]] || return 1
             sed -i '/nvidia.*620/d' "$U/pkgs"; printf '%s\n' "${OLD_PKGS[@]}" >> "$U/pkgs"; sort -u -o "$U/pkgs" "$U/pkgs"
             no_module "$NK"; no_libraries 620.85.02; module_files 610.1 7.2.11-300.fc45.x86_64; libraries 610.1 ;;
    " -V "*) : ;;
    *FILEDIGESTS*) if [[ " $* " == *" -q "* && -e $U/files-differ ]]; then echo other; else echo same; fi ;;
    " -qa --qf %{NAME}\\t%{NEVRA}"*) grep nvidia "$U/pkgs" | sed -E 's/^(.*)-[^-]+-[^-]+$/\1\t&/' ;;
    " -qa --qf %{NAME}\\t%{VERSION}"*) sed -nE 's/^(kernel[a-z-]*)-([0-9].*)$/\1\t\2/p' "$U/pkgs" ;;
    " -qa --qf %{NEVRA}"'\n kmod-nvidia* '*) grep -E '^a?kmod-nvidia' "$U/pkgs" || true ;;
    " -qa --qf %{NEVRA}"'\n '*akmod*) grep '^akmod' "$U/pkgs" || true ;;
    " -qa --qf %{NEVRA}"'\n ') cat "$U/pkgs" ;;
    " -qa --qf %{NAME}"*" xorg-x11-drv-nvidia* kmod-nvidia-"*) cat "$U/old-driver" 2>/dev/null || true ;;
    " -qa gpg-pubkey "*) [[ ! -e $U/rpmdb-broken ]] || return 1; cat "$U/keystore" ;;
    *"/negativo17-db "*" gpg-pubkey "*) echo 0c5d0f470484ae2fc40a9b6597f3008993e8909b ;;
    *" gpg-pubkey "*) echo 4f50a6114cd5c6976a7f1179655a4b02f577861e ;;
    *" -qpl "*) echo /lib/modules/7.3.6-300.fc45.x86_64/extra/nvidia/nvidia.ko.xz ;;
    *" -qp "*"SHA256HEADER"*) sed -n 2p "${!#}" ;;
    *" -q "*"SHA256HEADER"*) grep -qxF -- "${!#}" "$U/pkgs" || { echo "package ${!#} is not installed"; return 1; }; printf 'a%.0s' {1..64}; echo ;;
    *" -qp "*"NEVRA"*) f=${!#}; f=${f##*/}; echo "${f%.rpm}" ;;
    *" -qp "*"NAME"*) sed -n 2p "${!#}" ;;
    *" -qp "*) printf 620.85.02 ;;
    *" -qa "*) : ;;
    *" -q kernel-core "*) cat "$U/newest" ;;
    *) grep -qxF -- "${!#}" "$U/installed" "$U/pkgs" ;;
  esac
}
dnf() {
  if [[ $1 == --dump-main-config ]]; then echo "installonly_limit = 3"; return; fi
  if [[ $* == "upgrade --assumeno" ]]; then cat "$U/upgrade" 2>/dev/null; return 1; fi
  [[ $1 == --setopt=disable_excludes=\* ]] || { echo "excludes not lifted: $*" >> "$U/log"; return 1; }
  local k a store="" files=()
  for a in "$@"; do case $a in --store=*) store=${a#*=} ;; /*.rpm) files+=("$a") ;; esac; done
  case " $* " in
    *" repoquery "*) [[ ! -e $U/offline-fedora ]] || return 1
                     if [[ -e "$U/repos/${!#}.rpm" ]]; then echo "${!#}"; fi; return ;;
    *" download "*) local d; for a in "$@"; do case $a in --destdir=*) d=${a#*=} ;; esac; done
                    if [[ ${!#} == akmod* ]]; then printf 'x\n%s\n' "$(printf 'a%.0s' {1..64})" > "$d/${!#}.rpm"; return; fi
                    echo repos >> "$U/fetched"; cp "$U/repos/${!#}.rpm" "$d/"; return ;;
    *" remove "*)
      shift 4; if [[ ${1:-} == --store=* ]]; then shift; fi
      if [[ $store ]]; then
        { printf 'Remove @System %s\n' "$@"; if [[ -e $U/library-in-use && " $* " == *" libX11"* ]]; then echo "Remove @System steam-1-1.i686"; fi; } | store_plan "$store"
        return
      fi
      echo "remove $#" >> "$U/log"
      if [[ -e $U/scripts-broken ]]; then echo ">>> [RPM] %preun(kernel-core-$NK) scriptlet failed, exit status 127"; return 1; fi
      for a in "$@"; do sed -i "/^$a\$/d" "$U/pkgs"; done
      if [[ " $* " == *" nvidia-driver-620"* ]]; then no_libraries 620.85.02; no_module "$NK"; fi
      driver_unscripts; rm -f "$M/usr-modprobe.d/nvidia.conf"; return ;;
    *" libglvnd-glx.i686 "*)
      [[ ! -e $U/needs-updates ]] || printf 'Install updates libglvnd-1.7.0-10.fc45.i686\nUpgrade updates glibc-2.44-2.fc45.x86_64\nReplaced @System glibc-2.44-1.fc45.x86_64\n' | store_plan "$store"
      return ;;
  esac
  if [[ ${files[0]} == */old-rpms/* ]]; then  # putting RPM Fusion's packages back
    for a in "${files[@]}"; do a=${a##*/}; echo "${a%.rpm}" >> "$U/pkgs"; done; return
  fi
  if [[ " $* " == *" install "* ]]; then   # an update adds the new kernel first
    echo "kernel first $(printf '%s\n' "$@" | grep -c '/kernel.*rpm$')" >> "$U/log"
    [[ ! -e $U/kernel-fails ]] || { echo "Transaction failed" >&2; return 1; }
    for a in "${files[@]}"; do a=${a##*/}; echo "${a%.rpm}" >> "$U/pkgs"; done
    mkdir -p "$MODULES_DIR/$NK"; kernel_scripts
    if [[ -e $U/cut-at-kernel ]]; then kill -KILL $$; kill -KILL "$BASHPID"; fi
    return 0
  fi
  # The driver install. Like dnf5: caches the repo, imports its key.
  [[ " $* " == *" --setopt=install_weak_deps=False "* ]] || echo "recommended packages wanted" >> "$U/log"
  k=$(grep -o 'nv-guardian-negativo17.gpgkey=file://[^ ]*' <<<"$*"); k=${k#*file://}
  [[ $(cat "$k") == negativo17 ]] || echo "no key file for dnf" >> "$U/log"
  mkdir -p "$DNF_CACHE/nv-guardian-negativo17-759167a0c108b699/repodata"
  if [[ $store ]]; then
    { for a in "${files[@]}"; do a=${a##*/}; echo "Install @commandline ${a%.rpm}"; done
      echo "Install updates libX11-1.8.13-3.fc45.i686"
      sed -n 's/^\(.*nvidia.*-610.1-1.*\)$/Replaced @System \1/p' "$U/pkgs"
      if grep -q '^akmod' "$U/pkgs"; then echo "Remove @System $(grep '^akmod' "$U/pkgs")"; fi
      if [[ -e $U/needs-updates-late ]]; then echo "Upgrade updates mesa-libGL-26.2.8-1.fc45.x86_64"; fi
      if [[ -e $U/stranger ]]; then echo "Install @commandline evil-1-1.fc45.x86_64"; fi; } | store_plan "$store"
    if [[ -e $U/tamper ]]; then echo changed >> "${files[0]}"; fi
    return
  fi
  if [[ " $* " == *" --downloadonly "* ]]; then
    [[ ! -e $U/resolve-fails ]] || { echo "Problem: nothing provides x" >&2; return 1; }
    return 0
  fi
  for k in "$SN_NEG" "$SN_FED"; do grep -qxF "$k" "$U/keystore" || echo "$k" >> "$U/keystore"; done
  if [[ " $* " == *" --setopt=tsflags=test "* ]]; then
    echo "test run" >> "$U/tests"
    [[ ! -e $U/test-fails ]] || { echo "  - file /x from install of a conflicts with file from package b"; return 1; }
    return 0
  fi
  printf '%s\n' "$*" | grep -o -- '--action=remove .*--action=install' >> "$U/in-one" || true
  echo "install $(printf '%s\n' "$@" | grep -oE 'kernel[^/]*\.rpm$' | paste -sd' ')" >> "$U/log"
  cmp -s "$DNF_CONF" "$U/dnf.conf.before" || echo "dnf.conf changed before the install" >> "$U/log"
  echo "default-was $(grubby --default-kernel | sed 's/.*vmlinuz-//')" >> "$U/log"
  sed -i '/^akmod/d; /nvidia.*-610\.1-1/d' "$U/pkgs"; no_module 7.2.11-300.fc45.x86_64; no_libraries 610.1
  for a in "${files[@]}"; do a=${a##*/}; echo "${a%.rpm}" >> "$U/pkgs"; done; echo "libX11-1.8.13-3.fc45.i686" >> "$U/pkgs"
  echo "blacklist nouveau" > "$M/usr-modprobe.d/nvidia.conf"
  module_files 620.85.02 "$NK"; libraries 620.85.02
  if [[ -e $U/scripts-broken || -e $U/one-script-fails ]]; then
    echo ">>> Non-critical error in %posttrans scriptlet: kernel-core-0:$NK"
    echo ">>> [RPM] %posttrans(kernel-core-$NK) scriptlet failed, exit status 127"
  fi
  [[ ! -e $U/scripts-broken ]] || return 0   # dnf can exit 0 all the same
  driver_scripts; if [[ ! -e $BOOT_DIR/vmlinuz-$NK ]]; then kernel_scripts; fi
  [[ ! -e $U/killed ]] || { kill -KILL $$; kill -KILL "$BASHPID"; }
  [[ ! -e $U/install-fails ]] || { echo "Transaction failed" >&2; return 1; }
}
EOF
KP=(kernel kernel-core kernel-modules kernel-modules-core)
offer() {  # SOURCE SIGNER
  local k; mkdir -p "$U/$1"
  for k in "${KP[@]}"; do printf '%s\n%s-%s\n' "$2" "$k" "$UK" > "$U/$1/$k-$UK.rpm"; done
}
new_machine() {  # a fresh machine: no NVIDIA driver, an older kernel, odd dnf.conf
  rm -rf "$U" "$T/state" "$T/running" "$M/lib-modules" "${M:?}/lib64" "$M/firmware" "$M/proc" "$T/nvidia_version" "${M:?}/boot" "$M"/*-modprobe.d "$T/cache"; rm -f "$T/reboot-required"
  mkdir -p "$U/keys" "$U/repos" "$T/pki" "$T/state"
  rm -rf "${T:?}/dnf-cache"; mkdir -p "$T/dnf-cache/fedora-0123456789abcdef"; : > "$U/keystore"
  : > "$T/pki/key.der"; : > "$U/keys/RPM-GPG-KEY-fedora-45-x86_64"; : > "$U/installed"; : > "$U/log"; : > "$U/fetched"
  echo 7.2.11-300.fc45.x86_64 > "$U/newest"; echo 7.2.11-300.fc45.x86_64 > "$U/running"
  printf '%s\n' bash-5.3-1.fc45.x86_64 glibc-2.44-1.fc45.x86_64 kernel-core-7.2.11-300.fc45.x86_64 > "$U/pkgs"
  mkdir -p "$M/boot/grub2" "$M/boot/loader/entries" "$M/boot/efi/EFI" "$M/etc-modprobe.d" "$M/usr-modprobe.d" "$M/lib-modules/7.2.11-300.fc45.x86_64"
  echo old > "$M/boot/vmlinuz-7.2.11-300.fc45.x86_64"; echo old-image > "$M/boot/initramfs-7.2.11-300.fc45.x86_64.img"
  echo "options nomodeset  my.arg=1" > "$M/boot/loader/entries/id-7.2.11-300.fc45.x86_64.conf"
  printf 'saved_entry=id-7.2.11-300.fc45.x86_64\nboot_success=1\n' > "$M/boot/grub2/grubenv"; echo fw > "$M/boot/efi/EFI/x"
  ln -s vmlinuz-7.2.11-300.fc45.x86_64 "$M/boot/vmlinuz-link"; echo "options snd x=1" > "$M/etc-modprobe.d/mine.conf"
  echo 'GRUB_CMDLINE_LINUX="nomodeset  my.arg=1"' > "$T/grub"; echo "nomodeset  my.arg=1" > "$T/kernel_cmdline"
  chmod 644 "$M/boot/grub2/grubenv"; machine_state > "$U/before"
  printf '[main]\n# mine\nexclude = foo  bar\ngpgcheck=1' > "$T/dnf.conf"   # no final newline
  cp "$T/dnf.conf" "$U/dnf.conf.before"
}
# Everything an undo has to put back: packages, files with modes, modules.
machine_state() {
  sort "$U/pkgs"
  ( cd "$T" && find machine/boot machine/etc-modprobe.d machine/usr-modprobe.d machine/lib-modules grub kernel_cmdline \( -type f -exec sha256sum {} + \) -o -type d | sort
    find machine/boot machine/*-modprobe.d grub kernel_cmdline -printf '%M %l %p\n' | sort )
}
as_before() { machine_state | diff "$U/before" - >&2; }
untouched() { cmp -s "$T/dnf.conf" "$U/dnf.conf.before" && [[ ! -s $U/log && ! -e $T/state/state && ! -e $U/protected.conf ]]; }
held() { grep -q 'nv-guardian managed block' "$T/dnf.conf"; }
update() { sn "$T/up.sh" update --yes --progress; }

for src in koji archive repos; do
  new_machine; offer "$src" fedora; update
  expect "fresh machine, kernel only in $src: installs (exit 20)" test "$RC" = 20
  expect "kernel only in $src: four kernel RPMs, from there" test "$(sed -n 's/^https:\/\///;/^image$/!p' "$U/fetched" | sort | uniq -c | tr -s ' ')" = " 4 $src"
  expect "kernel only in $src: all in one transaction" grep -qE "^install kernel-7\.3\.6.* kernel-core-.* kernel-modules-7.* kernel-modules-core-" "$U/log"
  expect "kernel only in $src: hold written after the install" test -z "$(grep 'before the install' "$U/log")"
  expect "kernel only in $src: no recommended packages" test -z "$(grep recommended "$U/log")"
  expect "kernel only in $src: hold and protection are on" eval 'held && [[ -e $U/protected.conf && -e $T/state/state ]]'
done
expect "nouveau replaced: recorded as none" test "$(cat "$T/state/replaced-driver")" = none
expect "no unsigned Koji path or other address was used" test ! -e "$U/bad-urls"
# Notifications: the right word, and none when a front end shows the result.
printf 'source "$SN_T/up.sh"\nnotify_desktop() { echo "$1" >> "$SN_T/notified"; }\n' > "$T/up-notify.sh"
rm -f "$T/notified"; new_machine; offer koji fedora; sn "$T/up-notify.sh" update --yes
expect "first install: the notification says installed" test "$RC $(cat "$T/notified")" = "20 NVIDIA driver installed"
rm -f "$T/notified"; new_machine; offer koji fedora; sn "$T/up-notify.sh" update --yes --progress
expect "with --progress: no notification" test "$RC" = 20 -a ! -e "$T/notified"
expect "no old driver: that step is skipped" eval 'grep -qx "@@PROGRESS-SKIP 7 11 Replacing the old driver" <<<"$OUT" && ! grep -q "@@PROGRESS 7 " <<<"$OUT"'
expect "policy: only our image, only with the key" jq -e '.default[0].type == "reject"
  and (.transports.docker | keys) == ["ghcr.io/ublue-os/akmods-nvidia-open"]
  and .transports.docker["ghcr.io/ublue-os/akmods-nvidia-open"][0].type == "sigstoreSigned"' "$U/policy.json"
expect "policy: signatures are looked up" grep -q 'use-sigstore-attachments: true' "$U/registries.yaml"
expect "policy: the key is a valid public key" openssl pkey -pubin -in "$U/cosign.pub" -noout

new_machine; offer koji fedora; echo 7.3.7-300.fc45.x86_64 > "$U/newest"; update
expect "first install with a newer Fedora kernel installed: still installs" test "$RC" = 20
new_machine; printf '%s\n' "${KP[@]/%/-$UK}" > "$U/installed"; update
expect "kernel already installed: no kernel download" test "$RC $(cat "$U/fetched")" = "20 image"

# negativo17's key and cache: removed again, unless the key was there before.
# shellcheck disable=SC2034  # used inside eval
NEG=0c5d0f470484ae2fc40a9b6597f3008993e8909b FED=4f50a6114cd5c6976a7f1179655a4b02f577861e
OTHER=$(printf '1%.0s' {1..40})
MARK="$T/state/negativo17-key-added"
only_ours_gone() { [[ ! -e $T/dnf-cache/nv-guardian-negativo17-759167a0c108b699 && -d $T/dnf-cache/fedora-0123456789abcdef && ! -e $MARK ]]; }
keys_are() { [[ $(sort "$U/keystore") == "$(printf '%s\n' "$@" | sort)" ]]; }
new_machine; offer koji fedora; echo "$OTHER" > "$U/keystore"
mkdir -p "$T/dnf-cache/nv-guardian-negativo17-mine" "$T/dnf-cache/negativo17-nvidia-759167a0c108b699"; update
expect "we added negativo17's key: removed after the install" eval '[[ $RC = 20 ]] && keys_are "$OTHER" "$FED"'
expect "we added it: nothing else deleted" test "$(cat "$U/deleted-keys")" = "$NEG"
expect "our cache removed, every other one kept" eval 'only_ours_gone && [[ -d $T/dnf-cache/nv-guardian-negativo17-mine && -d $T/dnf-cache/negativo17-nvidia-759167a0c108b699 ]]'
new_machine; offer koji fedora; printf '%s\n' "$NEG" "$OTHER" > "$U/keystore"; update
expect "negativo17's key was there before: stays" eval '[[ $RC = 20 ]] && keys_are "$NEG" "$OTHER" "$FED"'
expect "key was there before: no delete tried, cache still cleaned" eval '[[ ! -e $U/deleted-keys ]] && only_ours_gone'
new_machine; offer koji fedora; touch "$U/install-fails"; update
expect "failed install, we added the key: removed" eval '[[ $RC = 43 ]] && keys_are "$FED" && only_ours_gone'
new_machine; offer koji fedora; touch "$U/install-fails"; echo "$NEG" > "$U/keystore"; update
expect "failed install, key was there before: stays" eval '[[ $RC = 43 ]] && keys_are "$NEG" "$FED" && only_ours_gone'
new_machine; offer koji fedora; touch "$U/killed"; update 2>/dev/null
expect "cut off in the middle: the key is left, and noted as ours" eval 'grep -qxF "$NEG" "$U/keystore" && [[ $(cat "$MARK") = "$NEG" ]]'
rm -rf "${T:?}"/tmp/nv-guardian.*   # a killed run can't remove its work folder
rm "$U/killed"; update
expect "next update: removes the key the cut-off run left" eval '[[ $RC = 20 ]] && keys_are "$FED" && only_ours_gone'
new_machine; offer koji fedora; touch "$U/delete-fails"; update
expect "key can't be removed: install is fine, warns, tries again later" eval '[[ $RC = 20 && $(cat "$MARK") = "$NEG" ]] && grep -q "couldn.t be removed" <<<"$OUT"'
new_machine; offer koji fedora; touch "$U/rpmdb-broken"; update
expect "keys can't be listed: stops before anything, deletes nothing" eval '[[ $RC = 1 && ! -e $U/deleted-keys ]] && untouched'
new_machine; offer koji fedora; touch "$U/no-negativo"; update
expect "negativo17's key can't be downloaded: exit 42, nothing changed" eval '[[ $RC = 42 ]] && untouched'
# Uninstall: the same rule.
uninstall_with_key() {  # [1: noted as ours]
  purge_reset; new_machine; mkdir -p "$T/dnf-cache/nv-guardian-negativo17-759167a0c108b699"
  printf '[main]\n' > "$T/dnf.conf"; printf '%s\n' "$NEG" "$OTHER" > "$U/keystore"
  if [[ ${1:-} ]]; then echo "$NEG" > "$MARK"; fi
  sn "$T/up.sh" purge --yes
}
uninstall_with_key 1
expect "uninstall, we added the key: removed, with our cache" eval '[[ $RC = 0 ]] && keys_are "$OTHER" && only_ours_gone'
uninstall_with_key
expect "uninstall, key was there before: stays, our cache removed" eval '[[ $RC = 0 ]] && keys_are "$NEG" "$OTHER" && only_ours_gone'

# A check that can't confirm the image is genuine (e.g. a new Universal Blue key).
new_machine; offer koji fedora; echo 7.3.5-300.fc45.x86_64 > "$U/working"
sn "$T/up.sh" check-update --json
expect "check, genuine image: offered, unverified false" test "$RC $(jqv '"\(.update_available) \(.unverified)"')" = "10 true false"
for why in bad-signature unsigned-image; do
  sed -i 's/^DIGEST=.*/DIGEST=old/' "$T/state/available.state"
  touch "$U/$why"; sn "$T/up.sh" check-update --json
  expect "check can't verify ($why): exit 41, nothing offered" test "$RC $(jqv '"\(.update_available) \(.unverified)"')" = "41 null true"
  expect "check can't verify ($why): the reason is in error" grep -q "isn't signed with Universal Blue's key" <<<"$(jqv .error)"
  rm "${U:?}/${why:?}"
done
touch "$U/offline"; sn "$T/up.sh" check-update --json
expect "check offline: exit 1, not 'unverified'" test "$RC $(jqv .unverified)" = "1 false"
rm "$U/offline"; sn "$T/up.sh" check-update --json
expect "genuine again: offered again" test "$RC $(jqv '"\(.update_available) \(.unverified)"')" = "10 true false"
printf 'modinfo() { echo somebody; }\n' | cat "$T/up.sh" - > "$T/up-signer.sh"
sed -i 's/^DIGEST=.*/DIGEST=old/' "$T/state/available.state"; sn "$T/up-signer.sh" check-update --json
expect "check, driver module signed by someone else: exit 41" test "$RC $(jqv .unverified)" = "41 true"

# Install clicked while the daily check is running.
new_machine; offer koji fedora; hold_lock 1; update; wait "$HOLDER"
expect "update during a check: waits, then installs" eval '[[ $RC = 20 ]] && held'
expect "update during a check: says so in the progress" test "$(grep -m1 @@PROGRESS <<<"$OUT")" = "@@PROGRESS 1 11 Waiting for another check or update to finish"
expect "update waits as long as the daily check may take" eval 'grep -q "waiting up to 1800 seconds" <<<"$ERR" && grep -qx TimeoutStartSec=30min "$HERE/../systemd/nv-guardian-check.service"'
new_machine; offer koji fedora; printf 'UPDATE_LOCK_WAIT=0.2\n' | cat "$T/up.sh" - > "$T/up-busy.sh"
hold_lock 3; sn "$T/up-busy.sh" update --yes; wait "$HOLDER"
expect "the other run never ends: exit 50, nothing changed" eval '[[ $RC = 50 && ! -s $U/fetched ]] && untouched'

new_machine; offer koji fedora; touch "$U/install-fails"; update
expect "failed first install: undone (exit 43)" test "$RC" = 43
expect "failed first install: everything as before, arguments and grubenv too" as_before
expect "failed first install: the record is gone, the kernel packages are kept" test ! -e "$T/state/undo" -a -e "$T/cache/kernel/kernel-core-$UK.rpm"
expect "failed first install: the app is told the step failed" grep -qx '@@PROGRESS-UNDO 6 11 Putting everything back the way it was' <<<"$OUT"
expect "failed first install: dnf.conf byte for byte as before" cmp "$T/dnf.conf" "$U/dnf.conf.before"
expect "failed first install: not protected, not managed" test ! -e "$U/protected.conf" -a ! -e "$T/state/state"
new_machine; offer koji fedora; touch "$U/dracut-fails"; update
expect "first install fails after dnf: dnf.conf as before" eval '[[ $RC != 0 ]] && cmp "$T/dnf.conf" "$U/dnf.conf.before"'
expect "first install fails after dnf: undone (exit 43), everything as before" eval '[[ $RC = 43 ]] && as_before'
new_machine; offer koji fedora; printf 'protect_backend() { die "disk full"; }\n' | cat "$T/up.sh" - > "$T/up-late.sh"
sn "$T/up-late.sh" update --yes
expect "failure right after the hold was written: dnf.conf byte for byte" eval '[[ $RC = 43 ]] && as_before && cmp "$T/dnf.conf" "$U/dnf.conf.before"'
expect "failure right after the hold was written: no hold left in state" test ! -e "$T/state/dnf-excludes" -a ! -e "$T/state/state"


# Package scripts that fail (release 6 in the VM: all of them, exit 127).
new_machine; offer koji fedora; touch "$U/one-script-fails"; update
expect "a failed package script counts, though dnf exits 0" eval '[[ $RC = 43 ]] && as_before && grep -q "package scripts failed" <<<"$OUT"'
new_machine; offer koji fedora; touch "$U/scripts-broken"; update
expect "no script works, not even to undo: still as before" eval '[[ $RC = 43 ]] && as_before && grep -q "erase without" "$U/log"'
touch "$U/erase-fails"; update
expect "the undo fails: exit 44, nothing claimed" eval '[[ $RC = 44 ]] && ! grep -q Undone <<<"$OUT"'
expect "the undo fails: every leftover is named" eval 'grep -qx "@@LEFT The package kernel-core-$UK is still installed." <<<"$OUT"'
expect "the undo fails: nouveau isn't left turned off all the same" eval '[[ ! -e $M/usr-modprobe.d/nvidia.conf ]] && ! grep -rq blacklist= "$M/boot/loader"'
rm "$U/erase-fails" "$U/scripts-broken"; touch "$U/resolve-fails"; update
expect "next try: cleans up what was left first" eval '[[ $RC = 42 ]] && as_before'

# RPM Fusion's driver was installed.
new_machine; offer koji fedora; echo akmod-nvidia-3:620-1.fc45.x86_64 >> "$U/pkgs"; machine_state > "$U/before"
touch "$U/install-fails"; update
expect "failed switch from RPM Fusion: its package is put back" eval '[[ $RC = 43 ]] && as_before'
expect "... and nothing is recorded as replaced" test ! -e "$T/state/replaced-driver"
rm "$U/install-fails"; echo akmod-nvidia > "$U/old-driver"; update
expect "RPM Fusion's driver replaced: recorded" test "$RC:$(cat "$T/state/replaced-driver")" = 20:rpmfusion

# Makes the last time a run was alive older: "backdate_alive '1 hour ago'". A run that was
# killed leaves its undo_keep_alive loop behind for a moment, and one last touch from that
# would make it new again. So wait until none of its processes is left.
backdate_alive() {
  local f a left=1 _
  for _ in {1..300}; do
    left=0
    for f in /proc/[0-9]*/cmdline; do
      a=""; { IFS= read -r -d '' a < "$f"; } 2>/dev/null || true
      if [[ $a == "$T/realbin/bash" ]]; then left=1; break; fi
    done
    (( left )) || break
    sleep 0.1
  done
  (( ! left )) || echo "a killed run's processes are still there" >&2
  touch -d "$1" "$T/state/undo/alive"
}

# Cut off in the middle.
cut_off() { new_machine; offer koji fedora; touch "$U/killed"; update 2>/dev/null; rm -rf "${T:?}"/tmp/nv-guardian.* "$U/killed"; touch "$U/resolve-fails"; }
cut_off
expect "cut off: nouveau is off and the record is there" test -e "$M/usr-modprobe.d/nvidia.conf" -a -e "$T/state/undo/alive"
update
expect "cut off, next update: arguments, grubenv and the rest exactly as before" eval '[[ $RC = 42 ]] && as_before'
cut_off; backdate_alive '1 hour ago'   # hours later, after a restart:
find "$M/boot" "$T/grub" "$T/kernel_cmdline" -type f -exec touch -d '1 hour ago' {} +
sed -i 's/^boot_success=.*/boot_success=0/' "$M/boot/grub2/grubenv"
echo "options ro rd.driver.blacklist=nouveau,nova-core my.arg=1 added.later=1" > "$M/boot/loader/entries/id-7.2.11-300.fc45.x86_64.conf"
update
expect "cut off, restarted: grub settings exactly as before" eval '[[ $(cat "$T/grub") == "GRUB_CMDLINE_LINUX=\"nomodeset  my.arg=1\"" && $(cat "$T/kernel_cmdline") == "nomodeset  my.arg=1" ]]'
expect "cut off, restarted: default entry back, boot counter and mode right" eval '[[ $(paste -sd" " "$M/boot/grub2/grubenv") == "saved_entry=id-7.2.11-300.fc45.x86_64 boot_success=0" && $(stat -c %a "$M/boot/grub2/grubenv") == 644 ]]'
expect "cut off, changed since: the change stays, the driver's argument goes" test "$(cat "$M/boot/loader/entries/id-7.2.11-300.fc45.x86_64.conf")" = "options ro my.arg=1 added.later=1"
expect "cut off, restarted: no package, kernel file or module setting left" eval '! ls "$M"/boot/*7.3.6* "$M"/boot/.*7.3.6* "$M"/usr-modprobe.d/nvidia.conf 2>/dev/null && ! grep -E "nvidia|7\.3\.6" "$U/pkgs"'
cut_off; touch "$U/library-in-use"; echo steam-1-1.i686 >> "$U/pkgs"; update
expect "cut off, a library is in use since: it stays, the driver goes" eval 'grep -q steam "$U/pkgs" && grep -q libX11 "$U/pkgs" && ! grep -E "nvidia|7\.3\.6" "$U/pkgs"'
cut_off; echo "$UK" > "$U/running"; update
expect "cut off, running the new kernel: it stays, without the driver" eval 'grep -q "^kernel-core-$UK" "$U/pkgs" && ! grep -q nvidia "$U/pkgs" && ! grep -rq blacklist= "$M/boot/loader" && [[ -e $M/boot/vmlinuz-$UK ]]'

# Fedora's own updates come first.
new_machine; offer koji fedora; touch "$U/needs-updates"; update
expect "missing updates: exit 45 before the big download" eval '[[ $RC = 45 && ! -s $U/fetched ]] && untouched && as_before'
expect "missing updates: says what to do, and which packages" eval 'grep -q "Install Fedora.s updates first" <<<"$ERR" && grep -q "glibc-2.44-2.fc45.x86_64" <<<"$OUT"'
expect "missing updates, size unknown: nothing made up" eval '[[ $OUT != *@@UPDATES* ]]'
# As dnf 5 in Fedora 45 prints it.
cat > "$T/upgrade-out" <<'EOF'
Repositories loaded.
Package              Arch   Version          Repository                            Size
Upgrading:
 curl                x86_64 0:8.21.0-12.fc45 updates                          487.9 KiB
   replacing curl    x86_64 0:8.21.0-10.fc45 eaedae6a96d848f4a879b590bf50f804 487.9 KiB
Installing dependencies:
 newlib              x86_64 0:1-1.fc45       updates                            1.1 MiB

Transaction Summary:
 Installing:         1 package
 Upgrading:        411 packages
 Replacing:        411 packages

Total size of inbound packages is 900 MiB. Need to download 729 MiB.
After this operation, 72 B extra will be used (install 2 MiB, remove 2 MiB).
Operation aborted by the user.
EOF
new_machine; offer koji fedora; touch "$U/needs-updates"; cp "$T/upgrade-out" "$U/upgrade"; update
expect "missing updates: how many and how big, from dnf" eval '[[ $RC = 45 ]] && grep -qx "@@UPDATES 412 729 MiB" <<<"$OUT" && untouched && as_before'
new_machine; offer koji fedora; touch "$U/needs-updates-late"; update
expect "only the full plan shows it: exit 45, nothing changed" eval '[[ $RC = 45 ]] && untouched && as_before'

# Downloads that break off.
new_machine; offer koji fedora; echo 3 > "$U/resets"; update
expect "connection reset three times: resumes and installs" eval '[[ $RC = 20 && $(paste -sd" " "$U/resumed") == "kernel-$UK.rpm from 10 kernel-$UK.rpm from 20 kernel-$UK.rpm from 30" ]]'
new_machine; offer koji fedora; echo 2 > "$U/resets"; touch "$U/no-resume"; update
expect "server can't resume: starts over and installs" test "$RC" = 20
new_machine; offer koji fedora; printf 'fedora\nkernel-core-7.3.6-300.fc45.x86_64 plus a longer file\n' > "$U/koji/kernel-core-$UK.rpm"
echo 5 > "$U/resets"; update
expect "five tries fail: exit 46, the part is kept" eval '[[ $RC = 46 && -s $T/cache/kernel/kernel-$UK.rpm.part ]] && untouched'
offer koji fedora; : > "$U/resumed"; update
expect "next run carries on with the part" eval '[[ $RC = 20 ]] && grep -q "^kernel-$UK.rpm from" "$U/resumed"'
expect "after the install the downloads are gone" test ! -e "$T/cache/kernel"
new_machine; offer koji fedora; mkdir -p "$T/cache/kernel"; echo damaged > "$T/cache/kernel/kernel-core-$UK.rpm.part"
echo "https://koji.test/kernel/7.3.6/300.fc45/data/signed/f577861e/x86_64/kernel-core-$UK.rpm" > "$T/cache/kernel/kernel-core-$UK.rpm.part.url"; update
expect "signature is wrong after resuming: downloaded again, whole" eval '[[ $RC = 20 ]] && grep -q "isn.t intact after resuming" <<<"$OUT"'
new_machine; offer koji fedora; touch "$U/resolve-fails"; update; : > "$U/fetched"; printf 'nobody\nkernel-core-%s\n' "$UK" > "$T/cache/kernel/kernel-core-$UK.rpm"; rm "$U/resolve-fails"; update
expect "kept packages are checked again; only a bad one is downloaded" eval '[[ $RC = 20 && $(grep -c koji "$U/fetched") = 1 ]]'

# Every file dnf gets was verified here.
new_machine; offer koji fedora; update
expect "the log names every verified file and why dnf skips its check" eval '[[ $(grep -c "rpm: signed by Fedora" <<<"$OUT") = 4 && $(grep -c "rpm: from the image signed by Universal Blue" <<<"$OUT") = 2 ]] && grep -q "All 6 package files were verified" <<<"$OUT" && grep -q "will install 6 of them.*skipped OpenPGP checks" <<<"$OUT"'
for why in tamper stranger bad-layer; do
  new_machine; offer koji fedora; touch "$U/$why"; update
  expect "unverified file ($why): refused (exit 41), nothing changed" eval '[[ $RC = 41 ]] && untouched && as_before'
done

new_machine; offer koji fedora; update          # a working setup
expect "working setup has its hold, and a copy of the driver" eval 'held && [[ $(ls "$T/state/safety-copy/rpms" | wc -l) = 2 && -s $T/state/safety-copy/SHA256SUMS ]]'
echo 7.4.0-300.fc45.x86_64 > "$U/working"; sed -i 's/^IMG_DIGEST=.*/IMG_DIGEST=old/' "$T/state/state"; : > "$U/log"; update
expect "working setup never goes back to an older kernel" eval '[[ $RC = 0 && ! -s $U/log ]]'

# ---------------------------------------------------------------------------
echo "# updating a working driver: it can always go back"
OK_=7.2.11-300.fc45.x86_64 COPY="$T/state/safety-copy"
make_copy() {
  rm -rf "${COPY:?}"; mkdir -p "$COPY/rpms"
  local p
  for p in "kmod-nvidia-$OK_-610.1-1.fc45.x86_64" nvidia-driver-610.1-1.fc45.x86_64; do printf 'ub\n%s\n' "$(printf 'a%.0s' {1..64})" > "$COPY/rpms/$p.rpm"; done
  redo_sums
}
redo_sums() { ( cd "$COPY/rpms" && sha256sum -- *.rpm > ../SHA256SUMS ); }
# shellcheck disable=SC2034  # used by the functions from up.sh
driver_files() { ( MODULES_DIR="$M/lib-modules" LIB_DIR="$M/lib64" FIRMWARE_DIR="$M/firmware"
  eval "$(sed -n '/^module_files() {/,/^}/p; /^libraries() {/,/^}/p' "$T/up.sh")"; module_files "$1" "$2"; libraries "$1" ); }
working_machine() {  # driver 610.1 on kernel 7.2.11, held, with its copy
  new_machine; offer koji fedora
  printf '%s\n' "kmod-nvidia-$OK_-610.1-1.fc45.x86_64" nvidia-driver-610.1-1.fc45.x86_64 >> "$U/pkgs"; sort -o "$U/pkgs" "$U/pkgs"
  echo "$OK_" > "$U/working"; driver_files 610.1 "$OK_"; echo "image $OK_" > "$M/boot/initramfs-$OK_.img"
  echo "blacklist nouveau" > "$M/usr-modprobe.d/nvidia.conf"
  printf '[main]\n# mine\nexclude = foo\n# >>> nv-guardian managed block (do not edit) >>>\nexcludepkgs=foo,kernel*\n# <<< nv-guardian managed block <<<\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$U/dnf.conf.before"
  printf 'KVER=%s\nDRIVER_VER=610.1\nIMG_DIGEST=sha256:%s\n' "$OK_" "$(printf 'd%.0s' {1..64})" > "$T/state/state"; cp "$T/state/state" "$U/state.before"
  echo protected > "$U/protected.conf"; make_copy; machine_state > "$U/before"
}
# Packages, startup files, module, dnf.conf and our own record.
# shellcheck disable=SC2012  # plain file names
all_back() { as_before && cmp "$T/dnf.conf" "$U/dnf.conf.before" && cmp "$T/state/state" "$U/state.before" && [[ -e $U/protected.conf && ! -e $T/state/undo && $(ls "$COPY/rpms" | wc -l) = 2 ]]; }
not_started() { all_back && [[ ! -s $U/log ]]; }
service_is() { [[ $(grep recover "$U/units" | tail -n1) == "$1 nv-guardian-recover.service" ]]; }
recover() { sn "$T/up.sh" recover; }

working_machine; update
expect "update: exit 20, the new driver is in and its copy saved" eval '[[ $RC = 20 ]] && ls "$COPY/rpms" | grep -q 620.85.02 && ! ls "$COPY/rpms" | grep -q 610.1 && grep -q "^DRIVER_VER=620.85.02" "$T/state/state"'
expect "update: the kernel goes in first, the old one stays the default until the end" eval '[[ $(grep -E "^(kernel first|default-was)" "$U/log" | paste -sd";") == "kernel first 4;default-was $OK_" ]] && grep -q "saved_entry=id-$UK" "$M/boot/grub2/grubenv"'
expect "update: the service was on during it, and is off again" eval 'grep -qx "enable nv-guardian-recover.service" "$U/units" && service_is disable && [[ ! -e $T/state/undo && ! -e $T/state/undo.done ]]'
expect "update: the kernel and the swap are steps of their own" eval '[[ $(grep -oE "^@@PROGRESS[A-Z-]* [67] .*" <<<"$OUT" | paste -sd"|") == "@@PROGRESS 6 11 Installing the new kernel|@@PROGRESS 7 11 Replacing the old driver" ]]'
expect "update: step 4 is the copy" grep -qx '@@PROGRESS 4 11 Saving a copy of your current driver' <<<"$OUT"
expect "update: only one image downloaded" test "$(grep -c image "$U/fetched")" = 1

# The same driver version for a new kernel (a real PC, 620.85.02 for 7.3.7 and 7.3.8): the module
# package has the installed one's name and version. Like dnf5, "install" leaves those out.
cat > "$T/same-version.sh" <<'EOF'
source "$SN_T/common.sh"
D="$SN_T/same"
rpm() {   # a package file has its name and version, and its header's checksum
  case "$*" in
    *"-qp --qf %{NEVRA}"*) sed -n 1p "${!#}"; ;;
    *"-qp --qf %{SHA256HEADER}"*) sed -n 2p "${!#}" ;;
    *"-q --qf %{SHA256HEADER}"*) awk -v n="${!#}" '$1 == n { print $2; ok = 1 } END { exit !ok }' "$D/installed" ;;
    *) return 1 ;;
  esac
}
dnf() {
  local a action="" n
  for a in "$@"; do
    case $a in --action=*) action=${a#*=}; continue ;; /*.rpm) ;; *) continue ;; esac
    n=$(sed -n 1p "$a")
    if grep -q "^$n " "$D/installed"; then
      if [[ $action == reinstall && ! -e $D/leaves-out ]]; then printf 'Reinstall\t@commandline\t%s\nReplaced\t@System\t%s\n' "$n" "$n"; fi
    elif [[ $action == install ]]; then printf 'Install\t@commandline\t%s\n' "$n"
    else echo "not installed: $n" >&2; return 1; fi
  done
}
fedora_release() { echo 45; }
main() {
  WORKDIR="$D"; KERNEL_FILES=(); KMOD_RPM="$D/kmod.rpm" NVRPMS=("$D/driver.rpm" "$D/new.rpm")
  : > "$D/verified-kernel"; sha256sum "$D"/*.rpm > "$D/verified-image"
  dnf_install_driver -y > "$SN_T/same-plan"; verify_local_packages "$SN_T/same-plan"
}
EOF
same_version() {  # HEADER of the installed module package
  rm -rf "${T:?}/same"; mkdir "$T/same"; h() { printf "$1%.0s" {1..64}; }
  printf 'kmod-nvidia-3:620.85.02-2.fc45.x86_64\n%s\n' "$(h b)" > "$T/same/kmod.rpm"
  printf 'nvidia-driver-3:620.85.02-1.fc45.x86_64\n%s\n' "$(h c)" > "$T/same/driver.rpm"
  printf 'nvidia-extra-3:620.85.02-1.fc45.x86_64\n%s\n' "$(h d)" > "$T/same/new.rpm"
  printf 'kmod-nvidia-3:620.85.02-2.fc45.x86_64 %s\nnvidia-driver-3:620.85.02-1.fc45.x86_64 %s\n' "$(h "$1")" "$(h c)" > "$T/same/installed"
}
same_version a; sn "$T/same-version.sh"
expect "same driver version, other kernel: the module package is replaced, what's the same stays" test "$RC $(awk '{ print $1, $3 }' "$T/same-plan" | paste -sd'|')" = "0 Reinstall kmod-nvidia-3:620.85.02-2.fc45.x86_64|Replaced kmod-nvidia-3:620.85.02-2.fc45.x86_64|Install nvidia-extra-3:620.85.02-1.fc45.x86_64"
same_version b; sn "$T/same-version.sh"
expect "the module package is already this build: left alone" test "$RC $(cut -f3 "$T/same-plan")" = "0 nvidia-extra-3:620.85.02-1.fc45.x86_64"
same_version a; touch "$T/same/leaves-out"; sn "$T/same-version.sh"
expect "dnf would leave the module package out: stops before any change (exit 42)" eval '[[ $RC = 42 && $ERR == *"dnf would leave out: kmod-nvidia-3:620.85.02-2.fc45.x86_64. Nothing was changed."* ]]'

# Every stage can fail, and the old driver is back.
for why in kernel-fails no-kernel-image install-fails one-script-fails dracut-fails dracut-garbage; do
  working_machine; touch "$U/$why"; update
  expect "update fails ($why): exit 43, everything as before" eval '[[ $RC = 43 ]] && all_back && service_is disable'
done
expect "unusable startup image: says so" grep -q "isn't usable" <<<"$OUT"
working_machine; touch "$U/kernel-fails"; update
expect "update fails before the driver was touched: the driver isn't reinstalled" eval '! grep -q ^back "$U/log"'
working_machine; sn "$T/up-late.sh" update --yes
expect "update fails at the very end: hold, state and driver as before" eval '[[ $RC = 43 ]] && all_back'
working_machine; touch "$U/dracut-fails" "$U/back-fails"; update
expect "the old driver can't be put back: exit 44, says what's missing" eval '[[ $RC = 44 ]] && grep -q "^@@LEFT The package nvidia-driver-610.1-1.fc45.x86_64 was removed" <<<"$OUT" && ! grep -q Undone <<<"$OUT"'
rm "${U:?}/dracut-fails" "${U:?}/back-fails"; : > "$U/log"; update
expect "... and the next update starts by putting it back" eval '[[ $RC = 20 ]] && grep -q "^back 2" "$U/log"'
working_machine; touch "$U/dracut-fails" "$U/no-net"
printf 'depmod() { [[ ! -e $U/damaged ]] || return 0; : > "$U/damaged"; echo x >> "$STATE_DIR/safety-copy/rpms/nvidia-driver-610.1-1.fc45.x86_64.rpm"; if [[ -e $U/sums-too ]]; then echo x >> "$STATE_DIR/safety-copy/SHA256SUMS"; fi; }\n' | cat "$T/up.sh" - > "$T/up-damage.sh"; sn "$T/up-damage.sh" update --yes --progress
expect "the copy was damaged meanwhile, offline: never installed" eval '[[ $RC = 44 ]] && ! grep -q ^back "$U/log" && grep -qx "@@LEFT The saved copy of the previous driver is damaged, so it wasn.t used." <<<"$OUT"'
for how in old-image sums-too; do
  working_machine; touch "$U/dracut-fails" "$U/old-image" "$U/$how"; sn "$T/up-damage.sh" update --yes --progress
  expect "damaged ($how), online: the same version is downloaded again, verified and used" eval '[[ $RC = 43 ]] && all_back && grep -qx "old image" "$U/fetched" && ( cd "$COPY/rpms" && sha256sum --status -c ../SHA256SUMS )'
done
for how in none old-image-unsigned old-image-other; do
  working_machine; touch "$U/dracut-fails" "$U/$how"; if [[ $how != none ]]; then touch "$U/old-image"; fi; sn "$T/up-damage.sh" update --yes --progress
  expect "damaged, online, but the download is no good ($how): never installed" eval '[[ $RC = 44 ]] && ! grep -q ^back "$U/log" && grep -qx "@@LEFT The saved copy of the previous driver is damaged, and that version couldn.t be downloaded again." <<<"$OUT"'
done

# The driver can't be put back: nouveau may start, until the next update. Never otherwise.
OFF="rd.driver.blacklist=nouveau,nova-core"
blocked_machine() {  # as after a real install: module settings and arguments keep nouveau off
  working_machine; touch "$M/lib-modules/$OK_/nouveau.ko.xz"
  printf 'blacklist nouveau\nblacklist nova_core\noptions nvidia x=1\n' > "$M/usr-modprobe.d/nvidia.conf"
  printf '# a guide said so\nblacklist nouveau  # old\noptions nouveau modeset=0\n' > "$M/etc-modprobe.d/guide.conf"
  echo "options ro my.arg=1 $OFF quiet" > "$M/boot/loader/entries/id-$OK_.conf"
  echo "GRUB_CMDLINE_LINUX=\"my.arg=1 $OFF quiet\"" > "$T/grub"; echo "ro my.arg=1 $OFF quiet" > "$T/kernel_cmdline"
  machine_state > "$U/before"
}
fallback_on() {
  ! grep -rqE '^(blacklist|options) +nouveau' "$M"/*-modprobe.d && ! grep -rq 'blacklist=' "$M/boot/loader" "$T/grub" "$T/kernel_cmdline" \
    && grep -q '^options ro .*my.arg=1' "$M/boot/loader/entries/id-$OK_.conf" \
    && grep -qx RESULT=nouveau "$T/state/recovery"
}
no_fallback() { [[ $OUT$ERR != *BASIC-DRIVER* && $OUT$ERR != *"basic graphics driver"* ]] && ! grep -q "args off" "$U/log" && ! grep -rq "until the NVIDIA driver is back" "$M" && ! grep -qs RESULT=nouveau "$T/state/recovery"; }
blocked_machine; touch "$U/dracut-fails" "$U/no-net"; sn "$T/up-damage.sh" update --yes --progress
expect "only what's about nouveau went" eval 'grep -qx "options ro my.arg=1 quiet" "$M/boot/loader/entries/id-$OK_.conf" && grep -qx "blacklist nova_core" "$M/usr-modprobe.d/nvidia.conf"'
expect "no way back to the driver: nouveau may start, and the app is told" eval '[[ $RC = 44 ]] && fallback_on && grep -qx "@@BASIC-DRIVER" <<<"$OUT" && grep -q "The next update puts the NVIDIA driver back" <<<"$OUT"'
sn "$T/up.sh" status --json
expect "status says so too" test "$(jqv .recovery.result)" = nouveau
rm "${U:?}/dracut-fails" "${U:?}/no-net"; touch "$U/old-image" "$U/resolve-fails"; update
expect "next update, online: the old driver and every block are back first, exactly" eval '[[ $RC = 42 ]] && all_back && grep -qx RESULT=restored "$T/state/recovery"'
blocked_machine; touch "$U/dracut-fails" "$U/no-net"; sn "$T/up-damage.sh" update --yes --progress
backdate_alive '3 hours ago'; rm "${U:?}/dracut-fails" "${U:?}/no-net"; touch "$U/old-image" "$U/resolve-fails"; update
expect "the same hours later: our own changes aren't taken for somebody else's" eval '[[ $RC = 42 ]] && all_back'
blocked_machine; touch "$U/dracut-fails" "$U/no-net"; sn "$T/up-damage.sh" update --yes --progress
backdate_alive '3 hours ago'; echo "# mine" >> "$M/etc-modprobe.d/guide.conf"; rm "${U:?}/dracut-fails" "${U:?}/no-net"; touch "$U/old-image" "$U/resolve-fails"; update
expect "a file the user changed since keeps the change, and blocks again" eval '[[ $RC = 42 ]] && grep -qx "# mine" "$M/etc-modprobe.d/guide.conf" && grep -qx "options nouveau modeset=0" "$M/etc-modprobe.d/guide.conf"'
# Still offline the next time, and then an install that fails as well.
blocked_machine; touch "$U/dracut-fails" "$U/no-net"; sn "$T/up-damage.sh" update --yes --progress; touch "$U/offline" "$U/offline-fedora"; update
expect "next update still offline: nouveau may still start" eval '[[ $RC != 0 && $RC != 20 ]] && fallback_on'
rm -f "${U:?}/working" "${U:?}/no-net" "${U:?}/offline" "${U:?}/offline-fedora"; update
expect "an install after that fails and is undone: nouveau may still start" eval '[[ $RC = 43 ]] && fallback_on'
rm "${U:?}/dracut-fails"; update
expect "the next good install ends it: every block is back, the message is gone" eval '[[ $RC = 20 && ! -e $T/state/recovery ]] && grep -q "^blacklist nouveau" "$M/usr-modprobe.d/nvidia.conf" && grep -qx "options nouveau modeset=0" "$M/etc-modprobe.d/guide.conf" && ! grep -rq "until the NVIDIA driver is back" "$M"'
blocked_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"; touch "$U/no-net"; echo x >> "$COPY/rpms/nvidia-driver-610.1-1.fc45.x86_64.rpm"; recover
expect "the same at startup after a power cut" eval '[[ $RC = 44 ]] && fallback_on && service_is disable'
blocked_machine; rm -rf "${COPY:?}"; touch "$U/dracut-fails"; printf 'depmod() { no_module "$NK"; }\n' | cat "$T/up.sh" - > "$T/up-nomodule.sh"; sn "$T/up-nomodule.sh" update --yes --progress --without-copy
expect "updated without a way back, and no module is left: nouveau may start" eval '[[ $RC = 44 ]] && fallback_on && grep -qx "@@BASIC-DRIVER" <<<"$OUT"'
for why in none kernel-fails install-fails dracut-fails one-script-fails; do
  blocked_machine; touch "$U/$why"; update
  expect "the driver is fine ($why): nouveau stays off" eval '[[ $RC = 20 || $RC = 43 ]] && no_fallback && grep -q "^blacklist nouveau" "$M/usr-modprobe.d/nvidia.conf"'
done
blocked_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"; recover
expect "the driver is fine (recovered at startup): nouveau stays off" eval '[[ $RC = 0 ]] && no_fallback && all_back'
blocked_machine; rm -rf "${COPY:?}"; touch "$U/dracut-fails"; sn "$T/up.sh" update --yes --progress --without-copy
expect "a kernel with the new module can start: nouveau stays off" no_fallback
blocked_machine; rm "$M/lib-modules/$OK_/nouveau.ko.xz"; touch "$U/dracut-fails" "$U/no-net"; sn "$T/up-damage.sh" update --yes --progress
expect "undo fails, but this kernel has no nouveau: the settings aren't touched" eval '[[ $RC = 44 ]] && no_fallback'
# Cut off during the swap, and the copy is no good: what's left decides.
left_over() {  # WHAT: a power cut left the old driver like this
  blocked_machine
  if [[ ${2:-} ]]; then echo k > "$M/boot/vmlinuz-$2"; echo "image $2" > "$M/boot/initramfs-$2.img"; fi
  touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"; touch "$U/no-net"
  echo x >> "$COPY/rpms/nvidia-driver-610.1-1.fc45.x86_64.rpm"
  driver_files 610.1 "$OK_"; printf '%s\n' "kmod-nvidia-$OK_-610.1-1.fc45.x86_64" nvidia-driver-610.1-1.fc45.x86_64 >> "$U/pkgs"; sort -o "$U/pkgs" "$U/pkgs"
  case $1 in
    "no libraries") rm -r "${M:?}/lib64"; sed -i '/^nvidia-driver-610/d' "$U/pkgs" ;;
    "no main package") sed -i '/^nvidia-driver-610/d' "$U/pkgs" ;;
    "libraries of another version") rm -r "${M:?}/lib64"; driver_files 620.85.02 "$UK" ;;
    "a library is missing") rm "$M/lib64/libnvidia-glcore.so.610.1" ;;
    "a link is missing") rm "$M/lib64/libGLX_nvidia.so.0" ;;
    "a library of the new version") echo "v 620.85.02" > "$M/lib64/libGLX_nvidia.so.0" ;;
    "no firmware") rm -r "$M/firmware/nvidia/610.1" ;;
    "half the module") rm "$M/lib-modules/$OK_/nvidia-drm.ko.xz" ;;
  esac
}
for what in "no libraries" "no main package" "libraries of another version" "a library is missing" "a link is missing" "a library of the new version" "no firmware" "half the module"; do
  left_over "$what"; recover
  expect "a module is left, but ($what): nouveau may start, and the module goes" eval '[[ $RC = 44 ]] && fallback_on && grep -qx "erase leftovers" "$U/log" && [[ ! -e $M/lib-modules/$OK_/nvidia.ko.xz ]] && ! grep -q kmod-nvidia "$U/pkgs"'
  expect "... ($what): no word about using the driver after a restart" eval '[[ $OUT$ERR != *"Restart once more"* && ! -e $T/reboot-required ]] && grep -q "The next update puts the NVIDIA driver back" <<<"$ERR"'
done
rm "${U:?}/no-net"; touch "$U/old-image"; update
expect "... and the next update brings the driver and the blocks back" eval '[[ $RC = 20 && ! -e $T/state/recovery ]] && grep -q "^blacklist nouveau" "$M/usr-modprobe.d/nvidia.conf" && ! grep -rq "until the NVIDIA driver is back" "$M"'
left_over nothing; recover
expect "undo fails, but the driver is complete: nouveau stays off, nothing is removed" eval '[[ $RC = 44 ]] && no_fallback && ! grep -q "erase leftovers" "$U/log" && [[ -e $M/lib-modules/$OK_/nvidia.ko.xz ]] && grep -qx RESULT=incomplete "$T/state/recovery"'
expect "... and it says what's wrong, not 'restart'" eval '[[ $OUT$ERR != *"Restart once more"* && ! -e $T/reboot-required ]] && grep -q "couldn.t be put back completely. To repair it" <<<"$ERR"'
left_over "no libraries"; touch "$U/leftovers-stay"; recover
expect "the module can't be removed: the settings aren't touched, and it says so" eval '[[ $RC = 44 ]] && no_fallback && grep -q "^LEFT=The NVIDIA driver isn.t complete, and its module" "$T/state/recovery"'
left_over "no libraries" 7.1.1; driver_files 610.1 7.1.1; rm "$M/lib-modules/$OK_"/nvidia*; echo nvidia-driver-610.1-1.fc45.x86_64 >> "$U/pkgs"; recover
expect "another kernel has the complete driver: that one starts, nouveau stays off" eval '[[ $RC = 44 ]] && no_fallback && grep -q "saved_entry=id-7.1.1" "$M/boot/grub2/grubenv"'

# An update that was cut off is reported, whatever the service did.
cut_status() { sn "$T/up.sh" status --json; jqv '"\(.recovery.result) \(.kernel_mismatch)"'; }
working_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"
expect "cut off, the service never ran: status says unfinished" test "$(cut_status)" = "unfinished false"
sn "$T/up.sh" status --json; expect "... with a time" eval '[[ $(jqv .recovery.at) == 20*T* ]]'
sn "$T/up.sh" status; expect "... and in words" grep -q "interrupted or failed.*To repair it" <<<"$OUT"
echo "$UK" > "$U/working"; expect "the module is for another kernel than the one in charge: reported" test "$(cut_status)" = "unfinished true"
echo "$OK_" > "$U/working"; touch "$T/state/undo/tried"
expect "cut off during the recovery, its note lost: unfinished" test "$(cut_status)" = "unfinished false"
printf 'RESULT=restored\nAT=2026-01-01T00:00:00+00:00\n' > "$T/state/recovery"
expect "an old 'restored' doesn't hide it" test "$(cut_status)" = "unfinished false"
rm "$T/state/recovery"; mkdir -p "$M/proc/4242"; echo 4242 > "$T/running"; printf 'bash\0/usr/bin/nv-guardian-cli\0update\0' > "$M/proc/4242/cmdline"
expect "an update that's still running isn't 'interrupted'" test "$(cut_status)" = "null false"
printf 'firefox\0' > "$M/proc/4242/cmdline"
expect "its number belongs to another program by now: interrupted" test "$(cut_status)" = "unfinished false"
working_machine; printf 'RESULT=restored\nAT=2026-01-01T00:00:00+00:00\n' > "$T/state/recovery"; touch "$U/dracut-fails"; update
expect "a failed update that was undone leaves the earlier result alone" eval '[[ $RC = 43 && ! -e $T/running ]] && grep -q 2026-01-01 "$T/state/recovery"'
working_machine; touch "$U/dracut-fails" "$U/back-fails"; update
expect "an undo that fails right away is reported too" test "$(cut_status)" = "incomplete false"

# Another restart only if this start can't use the driver.
for how in "no card:" "loaded:610.1" "other version:620.85.02" "card, not loaded:" "other kernel:610.1"; do
  working_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"
  if [[ ${how#*:} ]]; then echo "${how#*:}" > "$T/nvidia_version"; fi
  case $how in card*) touch "$U/gpu" ;; "other kernel"*) echo "$UK" > "$U/running" ;; esac
  recover
  case $how in
    "no card"*|loaded*) expect "recovered (${how%:*}): no restart asked for" eval '[[ $RC = 0 && ! -e $T/reboot-required && $OUT$ERR != *"Restart once more"* ]]' ;;
    *) expect "recovered (${how%:*}): asks for a restart" eval '[[ $RC = 0 && -e $T/reboot-required ]] && grep -q "Restart once more" <<<"$OUT$ERR"' ;;
  esac
done

# Power cuts, and what the service does at the next start.
for why in cut-at-kernel killed cut-at-image; do
  working_machine; touch "$U/$why"; update 2>/dev/null
  expect "power cut ($why): the service is on" eval 'service_is enable && [[ -s $T/state/undo/update ]]'
  rm "${U:?}/${why:?}"; touch "$U/offline" "$U/offline-fedora" "$U/no-net"; recover
  expect "power cut ($why), next start, offline: everything as before, service off" eval '[[ $RC = 0 ]] && all_back && service_is disable && grep -qx RESULT=restored "$T/state/recovery"'
  expect "power cut ($why): the cut-off run's work folder is gone" test -z "$(ls -d "$T"/tmp/nv-guardian.* 2>/dev/null)"
done
sn "$T/up.sh" status --json
expect "status tells the app about it" test "$(jqv '.recovery | "\(.result) \(.left | length) \(.at | length > 9)"')" = "restored 0 true"
: > "$U/units"; : > "$U/log"; recover
expect "nothing was cut off: recover does nothing and turns itself off" eval '[[ $RC = 0 && ! -s $U/log ]] && service_is disable && all_back'
rm "${U:?}/offline" "${U:?}/offline-fedora" "${U:?}/no-net"; update
expect "the next good update clears the message" eval '[[ $RC = 20 && ! -e $T/state/recovery ]]'
working_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"; touch "$U/cut-the-recovery"; recover 2>/dev/null
expect "the recovery is cut off too: 'unfinished'" eval 'grep -qx RESULT=unfinished "$T/state/recovery" && [[ -e $T/state/undo/tried ]]'
rm "${U:?}/cut-the-recovery"; : > "$U/log"; recover
expect "no second try by itself" eval '[[ $RC = 0 && ! -s $U/log ]] && service_is disable && grep -q "already tried once" <<<"$ERR"'
touch "$U/resolve-fails"; update
expect "an update by hand puts it right, also if it then stops" eval '[[ $RC = 42 ]] && all_back && grep -qx RESULT=restored "$T/state/recovery"'
working_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"; touch "$U/back-fails"; recover
expect "the recovery fails: exit 44, 'incomplete' with what's missing, one try only" eval '[[ $RC = 44 ]] && grep -qx RESULT=incomplete "$T/state/recovery" && grep -q "^LEFT=The package" "$T/state/recovery" && service_is disable && [[ -e $T/state/undo/tried ]]'
# shellcheck disable=SC2034  # used inside eval
UNIT="$HERE/../systemd/nv-guardian-recover.service"
# The message on the startup screen.
cut_for_recovery() { working_machine; touch "$U/cut-at-image"; update 2>/dev/null; rm "${U:?}/cut-at-image"; }
MSG="--text=NV Guardian is restoring your previous driver. Don't turn off your computer."
cut_for_recovery; expect "an update shows nothing on the startup screen" test ! -e "$U/splash"; recover
expect "recovery: message shown, and cleared when done" test "$RC $(paste -sd'|' "$U/splash")" = "0 --ping|display-message $MSG|hide-message $MSG"
for why in no-splash splash-fails; do
  cut_for_recovery; touch "$U/$why"; recover
  expect "recovery without a working startup screen ($why): the same result" eval '[[ $RC = 0 ]] && all_back && grep -qx RESULT=restored "$T/state/recovery"'
done
cut_for_recovery; touch "$U/back-fails"; recover
expect "recovery fails: the message is cleared too" eval '[[ $RC = 44 ]] && tail -n1 "$U/splash" | grep -q ^hide-message'
: > "$U/splash"; recover
expect "nothing left to try: no message" test ! -s "$U/splash"
cut_for_recovery; touch "$U/old-image"; echo x >> "$COPY/rpms/nvidia-driver-610.1-1.fc45.x86_64.rpm"; recover
expect "startup, damaged copy, online: downloaded again with a time limit, and used" eval '[[ $RC = 0 ]] && all_back && grep -qx limited "$U/fetched"'
printf 'sleep() { :; }\nnetwork_works() { echo x >> "$U/asked"; (( $(wc -l < "$U/asked") > 2 )); }\n' | cat "$T/up.sh" - > "$T/up-slownet.sh"
cut_for_recovery; touch "$U/old-image"; echo x >> "$COPY/rpms/nvidia-driver-610.1-1.fc45.x86_64.rpm"; sn "$T/up-slownet.sh" recover
expect "startup: waits a moment for the network" eval '[[ $RC = 0 && $(wc -l < "$U/asked") = 3 ]] && all_back'
expect "the service keeps the startup screen until it's done" eval 'grep -qx "Before=display-manager.service plymouth-quit.service plymouth-quit-wait.service" "$UNIT" && grep -q "^After=.*plymouth-start.service" "$UNIT"'
expect "the service: only after a cut-off update, one try, can't hold up startup for good" eval 'grep -qx "ConditionPathExists=/var/lib/nv-guardian/undo/update" "$UNIT" && grep -qx "ConditionPathExists=!/var/lib/nv-guardian/undo/tried" "$UNIT" && grep -qx Restart=no "$UNIT" && grep -qx TimeoutStartSec=10min "$UNIT" && ! grep -qE "^(Requires|RequiredBy|FailureAction)=" "$UNIT"'
working_machine; touch "$U/enable-fails"; update
expect "the service can't be turned on: nothing changed" eval '[[ $RC = 42 ]] && not_started'
working_machine; mkdir -p "$T/state/undo.done" "$COPY.new" "$T/tmp/nv-guardian.abcd1234"; update
expect "leftovers of a run cut off right at the end are cleaned up" eval '[[ $RC = 20 && ! -e $T/state/undo.done && ! -e $COPY.new && ! -e $T/tmp/nv-guardian.abcd1234 ]]'

# The copy itself.
NVD="$COPY/rpms/nvidia-driver-610.1-1.fc45.x86_64.rpm"
bad_copy() {  # HOW
  working_machine; touch "$U/old-image"
  case $1 in
    missing) rm -rf "${COPY:?}" ;;
    "one package missing") rm "${NVD:?}"; redo_sums ;;
    "a checksum is wrong") echo x >> "$NVD" ;;
    "another build") printf 'ub\n%s\n' "$(printf 'b%.0s' {1..64})" > "$NVD"; redo_sums ;;
    "a damaged package") printf 'broken\n%s\n' "$(printf 'a%.0s' {1..64})" > "$NVD"; redo_sums ;;
    "an extra file") echo x > "$COPY/rpms/evil.rpm" ;;
  esac
}
for how in missing "one package missing" "a checksum is wrong" "another build" "a damaged package" "an extra file"; do
  bad_copy "$how"; touch "$U/dracut-fails"; update
  expect "copy ($how): downloaded again and verified, then used" eval '[[ $RC = 43 ]] && all_back && grep -qx "old image" "$U/fetched" && ! ls "$COPY/rpms" | grep -q evil'
done
bad_copy missing; touch "$U/old-image-unsigned"; update
expect "the old image isn't signed: not used, exit 51, nothing changed" eval '[[ $RC = 51 && ! -e $COPY && ! -s $U/log ]] && as_before'
bad_copy missing; touch "$U/files-differ"; update
expect "its files aren't those in rpm's database: exit 51, nothing changed" eval '[[ $RC = 51 && ! -s $U/log ]] && as_before'
working_machine; touch "$U/way-back-fails"; update
expect "rpm wouldn't take the copy: exit 51, nothing changed" eval '[[ $RC = 51 ]] && not_started'
working_machine; rm -rf "${COPY:?}"; update
expect "no copy anywhere: exit 51 before any download, nothing changed" eval '[[ $RC = 51 && ! -s $U/fetched && ! -s $U/log && ! -e $U/syslog ]] && as_before && grep -q "to go back to" <<<"$ERR"'
sn "$T/up.sh" update --yes --progress --without-copy
expect "no copy, confirmed: updates, and the system log says so" eval '[[ $RC = 20 ]] && grep -q "without a safety copy, as confirmed by the user" "$U/syslog" && grep -q "WITHOUT A WAY BACK" <<<"$ERR"'
# shellcheck disable=SC2034  # used in the eval strings below
NOCOPY=$'@@PROGRESS-SKIP 4 11 Saving a copy of your current driver\tno copy available'
expect "no copy, confirmed: that step is skipped, never shown as done" eval 'grep -qxF "$NOCOPY" <<<"$OUT" && ! grep -q "^@@PROGRESS 4 " <<<"$OUT"'
bad_copy missing; touch "$U/files-differ"; sn "$T/up.sh" update --yes --progress --without-copy
expect "the download doesn't match, confirmed: that step ends as skipped" eval '[[ $RC = 20 && $(grep "^@@PROGRESS[A-Z-]* 4 " <<<"$OUT" | tail -n1) = "$NOCOPY" ]]'
working_machine; touch "$U/way-back-fails"; sn "$T/up.sh" update --yes --progress --without-copy
expect "rpm wouldn't take the copy, confirmed: that step ends as skipped" eval '[[ $RC = 20 && $(grep "^@@PROGRESS[A-Z-]* 4 " <<<"$OUT" | tail -n1) = "$NOCOPY" ]]'
working_machine; sn "$T/up.sh" update --yes --progress --without-copy
expect "a good copy: that step isn't skipped" eval '[[ $RC = 20 ]] && grep -q "^@@PROGRESS 4 " <<<"$OUT" && ! grep -q "^@@PROGRESS-SKIP 4 " <<<"$OUT"'
working_machine; sn "$T/up.sh" update --yes --without-copy
expect "--without-copy with a good copy: still uses it" eval '[[ $RC = 20 && ! -e $U/syslog ]] && grep -q "enable nv-guardian-recover" "$U/units"'
working_machine; printf '%s\n' "${KP[@]/%/-$UK}" >> "$U/installed"; echo kernel > "$M/boot/vmlinuz-$UK"; echo "image $UK" > "$M/boot/initramfs-$UK.img"; echo "options ro" > "$M/boot/loader/entries/id-$UK.conf"; update
expect "update, kernel already there: that step is skipped, not the swap" eval '[[ $RC = 20 ]] && grep -qx "@@PROGRESS-SKIP 6 11 Installing the new kernel" <<<"$OUT" && grep -qx "@@PROGRESS 7 11 Replacing the old driver" <<<"$OUT"'
for args in "update --auto --without-copy" "status --without-copy"; do
  # shellcheck disable=SC2086
  sn "$T/up.sh" $args; expect "$args: refused" test "$RC" = 2
done

# Disk space.
for place in "boot 20" "tmp 1400" "state 700" "lib-modules 2000"; do
  working_machine; echo "$place" > "$U/df"; update
  expect "too little space ($place): exit 52 before any download, nothing changed" eval '[[ $RC = 52 && ! -s $U/fetched ]] && not_started && grep -qE "^@@LEFT .*/${place% *}: ${place#* } MB free, about [0-9]+ MB needed$" <<<"$OUT"'
done
bad_copy missing; echo "tmp 2000" > "$U/df"; update
expect "the copy's download counts too: exit 52" eval '[[ $RC = 52 && ! -s $U/fetched ]]'
working_machine; echo "tmp 2000" > "$U/df"; update
expect "... and the same space is enough without it" test "$RC" = 20
new_machine; offer koji fedora; echo "boot 20" > "$U/df"; update
expect "first install, too little space: exit 52, nothing changed" eval '[[ $RC = 52 && ! -s $U/fetched ]] && untouched'

# Whoever reads the output goes away (the app is killed): before the first change the run
# stops, after it the update is finished all the same. With SIGPIPE ignored, as Python
# leaves it for the helper, and with the default, as in a terminal.
cat > "$T/up-cut.sh" <<'EOF'
source "$SN_T/up.sh"
for f in progress progress_undo dnf dracut; do eval "orig_$(declare -f "$f")"; done
cut_here() {  # MOMENT
  local i
  [[ $(cat "$U/cut") == "$1" ]] || return 0
  : > "$U/cut"
  touch "$U/was-cut"
  kill -KILL "$(cat "$U/reader")"
  for (( i = 0; i < 100; i++ )); do kill -0 "$(cat "$U/reader")" 2>/dev/null || return 0; sleep 0.05; done
}
progress() { orig_progress "$@"; cut_here "step $1"; }
progress_undo() { orig_progress_undo "$@"; cut_here undo; }
dnf() {
  local rc=0
  if [[ " $* " != *" --store="* && " $* " != *" --downloadonly "* && " $* " != *tsflags=test* && $* == *.rpm* ]]; then
    if [[ " $* " == *" install "* ]]; then cut_here "dnf, kernel"; else cut_here "dnf, driver"; fi
    echo "dnf says something"
  fi
  orig_dnf "$@" || rc=$?
  return "$rc"
}
dracut() { cut_here dracut; echo "dracut says something"; orig_dracut "$@"; }
EOF
cut_update() {  # MOMENT ARGS...
  local moment=$1 reader; shift
  echo "$moment" > "$U/cut"; rm -f "$T/fifo"; mkfifo "$T/fifo"
  cat "$T/fifo" > "$U/seen" & reader=$!
  echo "$reader" > "$U/reader"
  RC=0
  ( if [[ ${DEFAULT_PIPE:-} != 1 ]]; then trap '' PIPE; fi
    PATH="$T/realbin" HOME="$T/home" TMPDIR="$T/tmp" LC_ALL=C.UTF-8 SN_SCRIPT="$SCRIPT" SN_MACHINE="$T/machine.sh" SN_STUBS="$T/up-cut.sh" \
      exec "$T/realbin/bash" "$HERE/harness.sh" update --yes --progress "$@" >"$T/fifo" 2>&1 </dev/null ) || RC=$?
  wait "$reader" 2>/dev/null
  OUT=$(cat "$U/seen") ERR=$(cat "$T/state/update.log" 2>/dev/null)
}
ran() { sn "$T/up.sh" status --json; test "$(jqv '"\(.last_run.result) \(.last_run.kind) \(.last_run.driver)"')" = "$1"; }
new_complete() {
  [[ -e $U/was-cut && $RC = 20 && ! -e $T/state/undo && ! -e $T/running && -e $T/reboot-required ]] && held \
    && grep -qx DRIVER_VER=620.85.02 "$T/state/state" && grep -q "saved_entry=id-$UK" "$M/boot/grub2/grubenv" \
    && grep -q "^image $UK" "$M/boot/initramfs-$UK.img" && [[ -z $(compgen -G "$T/tmp/nv-guardian.*") ]]
}
log_complete() { grep -q "Done. Restart to use kernel $UK" "$T/state/update.log" && grep -q "^@@PROGRESS 11 " "$T/state/update.log" && [[ $(stat -c %a "$T/state/update.log") = 644 ]]; }
for at in 1 2 3 4 5; do
  working_machine; cut_update "step $at"
  expect "reader gone in step $at: stops, nothing changed" eval '[[ -e $U/was-cut && $RC != 0 && $RC != 20 ]] && not_started'
  expect "... and status says so" eval 'sn "$T/up.sh" status --json; [[ $(jqv .last_run.result) = unchanged ]]'
done
for at in "step 6" "dnf, kernel" "step 7" "dnf, driver" "step 8" dracut "step 9" "step 10" "step 11"; do
  for how in copy without-copy install; do
    if [[ $how == install && $at == "dnf, kernel" ]]; then continue; fi   # one transaction
    if [[ $how == install && $at == "step 7" ]]; then continue; fi        # nothing to replace: skipped
    kind=update args=()
    case $how in
      copy) working_machine ;;
      without-copy) working_machine; rm -rf "${COPY:?}"; args=(--without-copy) ;;
      install) new_machine; offer koji fedora; kind=install ;;
    esac
    cut_update "$at" "${args[@]}"
    expect "reader gone ($how, $at): the new driver is complete" new_complete
    expect "... the rest is in the log" log_complete
    expect "... and status says so" ran "installed $kind 620.85.02"
  done
done
working_machine; DEFAULT_PIPE=1 cut_update "dnf, driver"
expect "the same from a terminal: the new driver is complete" eval 'new_complete && log_complete'
for at in dracut undo; do
  working_machine; touch "$U/dracut-fails"; cut_update "$at"
  expect "reader gone ($at), then the update fails: undone" eval '[[ -e $U/was-cut && $RC = 43 ]] && all_back'
  expect "... the undo is in the log, and status says so" eval 'grep -q "being undone" "$T/state/update.log" && ran "undone update 620.85.02"'
done
working_machine; rm -rf "${COPY:?}"; touch "$U/dracut-fails"; cut_update dracut --without-copy
expect "reader gone, no copy, the update fails: status says it didn't finish" eval '[[ $RC != 0 && $RC != 20 && $RC != 43 ]] && ran "failed update 620.85.02"'
working_machine; cut_update never
expect "nobody goes away: all the output arrives, the end included" eval '[[ $RC = 20 ]] && log_complete && cmp <(sed -n "/^@@PROGRESS 6 /,\$p" "$U/seen") <(sed 1d "$T/state/update.log")'
printf 'source "$SN_T/up.sh"\nupdate_log() { echo "$SN_T/no/such/folder/update.log"; }\n' > "$T/up-nolog.sh"
working_machine; sn "$T/up-nolog.sh" update --yes --progress
expect "the log can't be written: the update doesn't depend on it" eval '[[ $RC = 20 ]] && grep -q "^    saved a copy" <<<"$OUT"'
printf 'source "$SN_T/up.sh"\nundo_prepare() { return 1; }\n' > "$T/up-noundo.sh"
working_machine; sn "$T/up-noundo.sh" update --yes --progress
expect "what an undo needs can't be saved: nothing changed, and status says that" eval '[[ $RC = 42 ]] && not_started && ran "unchanged update 620.85.02"'

# The record of a run that was killed, or is still going.
working_machine; sn "$T/up.sh" status --json
expect "no update yet: no last run" test "$(jqv .last_run)" = null
rm -rf "${COPY:?}"; touch "$U/killed"; sn "$T/up.sh" update --yes --progress --without-copy 2>/dev/null
expect "killed while it installs, without a copy: interrupted" ran "interrupted update 620.85.02"
mkdir -p "$M/proc/4242"; sed -i 's/^PID=.*/PID=4242/' "$T/state/last-run"; printf 'bash\0/usr/bin/nv-guardian-cli\0update\0' > "$M/proc/4242/cmdline"
expect "that process is still there: running" ran "running update 620.85.02"
sed -i 's/^BOOT=.*/BOOT=another/' "$T/state/last-run"
expect "... but since a restart it's another one: interrupted" ran "interrupted update 620.85.02"
sed -i 's/^RESULT=.*/RESULT=checking/' "$T/state/last-run"
expect "killed before the first change: unchanged" ran "unchanged update 620.85.02"
printf 'source "$SN_T/up.sh"\nsave_copy() { kill -KILL $$; }\n' > "$T/up-late.sh"
working_machine; sn "$T/up-late.sh" update --yes --progress 2>/dev/null
expect "killed once the new driver is in place: installed" ran "installed update 620.85.02"
mkdir -p "$M/proc/4242"; sed -i 's/^PID=.*/PID=4242/' "$T/state/last-run"; printf 'bash\0/usr/bin/nv-guardian-cli\0update\0' > "$M/proc/4242/cmdline"
expect "... but while that process is still there: running, so nobody is told too early" ran "running update 620.85.02"
working_machine; sn "$T/up.sh" update --yes --dry-run
expect "a dry run leaves no record and no log" test "$RC" = 0 -a ! -e "$T/state/last-run" -a ! -e "$T/state/update.log"

# The oldest kernel goes after a good update, not before it.
working_machine; K1=7.1.1-300.fc45.x86_64 K2=7.2.1-300.fc45.x86_64
printf 'kernel-core-%s\n' "$K1" "$K2" >> "$U/pkgs"; printf '%s\n' "$K1" "$K2" "$OK_" "$UK" > "$U/newest"; update
expect "more kernels than dnf keeps: only the oldest goes" eval '[[ $RC = 20 ]] && ! grep -qF "core-$K1" "$U/pkgs" && grep -qF "core-$K2" "$U/pkgs" && grep -qF "core-$OK_" "$U/pkgs"'

new_machine; update
expect "kernel nowhere: exit 40" test "$RC" = 40
expect "kernel nowhere: nothing changed, image not downloaded" eval 'untouched && [[ ! -s $U/fetched ]]'
new_machine; offer koji fedora; rm "$U/koji/kernel-modules-$UK.rpm"; update
expect "one kernel package missing: exit 40, nothing changed" eval '[[ $RC = 40 ]] && untouched'
new_machine; touch "$U/no-image"; update
expect "no image for this Fedora: exit 40, nothing changed" eval '[[ $RC = 40 ]] && untouched'
new_machine; offer koji fedora; touch "$U/offline-fedora"; update
expect "Fedora unreachable, internet fine: exit 46, not 'unavailable'" eval '[[ $RC = 46 ]] && untouched'
expect "Fedora unreachable: says it's the server and temporary" grep -q "download server had a problem.*usually temporary" <<<"$ERR"
touch "$U/no-net"; update
expect "no internet: exit 42, says so" eval '[[ $RC = 42 ]] && untouched && grep -q "no internet connection" <<<"$ERR"'
new_machine; offer koji fedora; touch "$U/offline"; update
expect "registry unreachable: exit 42, nothing changed" eval '[[ $RC = 42 ]] && untouched'
new_machine; offer koji fedora; touch "$U/resolve-fails"; update
expect "dnf can't resolve it: exit 42, nothing changed" eval '[[ $RC = 42 ]] && untouched'
new_machine; offer koji fedora; touch "$U/test-fails"; update
expect "rpm's test run finds a conflict: exit 42, nothing changed" eval '[[ $RC = 42 ]] && untouched && grep -q "conflicts with file" <<<"$ERR"'
new_machine; offer koji fedora; printf '%s\n' akmod-nvidia "kmod-nvidia-$UK" > "$U/old-driver"; update
expect "RPM Fusion's driver and module go in the same transaction" test "$RC" = 20 -a "$(cat "$U/in-one")" = "--action=remove akmod-nvidia kmod-nvidia-$UK --action=install"

new_machine; offer repos nobody; offer koji nobody; update
expect "unsigned kernel: refused (exit 41), nothing changed" eval '[[ $RC = 41 ]] && untouched'
expect "unsigned kernel: says why" grep -q "good Fedora signature" <<<"$ERR"
new_machine; offer repos nobody; offer koji fedora; update
expect "unsigned copy in a repo: the signed one is used" eval '[[ $RC = 20 ]] && grep -q koji "$U/fetched"'
new_machine; offer koji fedora; printf 'fedora\nkernel-core-7.2.11-300.fc45.x86_64\n' > "$U/koji/kernel-core-$UK.rpm"; update
expect "signed but a different kernel: refused" eval '[[ $RC = 41 ]] && untouched'
new_machine; offer koji fedora; rm "$U/keys/"*; update
expect "Fedora's key missing: refused, nothing changed" eval '[[ $RC = 41 ]] && untouched'

for why in bad-signature unsigned-image; do
  new_machine; offer koji fedora; touch "$U/$why"; update
  expect "image check fails ($why): refused (exit 41), nothing changed" eval '[[ $RC = 41 ]] && untouched'
done
for conf in "VERIFY_IMAGE=off" "TEST_NO_GPU=1"; do
  echo "$conf" > "$M/nv-guardian.conf"; new_machine; offer koji fedora; touch "$U/bad-signature"; update
  expect "$conf doesn't skip the image check" eval '[[ $RC = 41 ]] && untouched'
done
rm -f "$M/nv-guardian.conf"
sed 's/^skopeo() {/unused_skopeo() {/' "$T/up.sh" > "$T/up-noskopeo.sh"
new_machine; offer koji fedora; sn "$T/up-noskopeo.sh" update --yes
expect "checking tool missing: refused (exit 41), nothing changed" eval '[[ $RC = 41 ]] && untouched'
expect "checking tool missing: says why" grep -q "signature can't be checked" <<<"$ERR"
sed -i '/(stubs: .*up-noskopeo.sh;/d' "$T/unexpected-commands" 2>/dev/null || true

new_machine; offer koji fedora; sn "$T/up.sh" can-install --json
expect "can-install: yes, from koji" test "$RC $(jqv '"\(.can_install) \(.kernel_source)"')" = "0 true koji"
new_machine; sn "$T/up.sh" can-install --json
expect "can-install: no (exit 40)" test "$RC $(jqv .can_install)" = "40 false"
new_machine; touch "$U/offline-fedora"; sn "$T/up.sh" can-install --json
expect "can-install: unknown when offline" test "$RC $(jqv .can_install)" = "1 null"
expect "can-install changes nothing" untouched
expect "no work folders left behind" test -z "$(ls -d "$T"/tmp/nv-guardian.* 2>/dev/null)"

# ---------------------------------------------------------------------------
echo "# check and status on a fake machine"
# A bare machine: no files, no system tools. Every result is known exactly.
rm -rf "$M"; mkdir -p "$M"; rm -rf "$T/state" "$T/dnf.conf" "$T/reboot-required" "$T/nvidia_version"
statuses() { jqv '[.checks[] | .id + "=" + .status] | join(",")'; }
sn - check --json
expect "bare machine: check --json is valid JSON" json_ok
expect "bare machine: check exits 30" test "$RC" = 30
expect "bare machine: kernel from the fake uname" test "$(jqv .kernel)" = 7.3.6-300.fc45.x86_64
expect "bare machine: every check as expected" test "$(statuses)" = "secure_boot=warn,tpm=fail,iommu=fail,lockdown=fail,kexec=warn,bpf_lsm=fail,unsigned_modules=pass,module_signer=pass,foreign_mok=warn,akmod_installed=warn,gpu_blacklist=warn,kargs=fail,flatpak_runtime=pass"

# A machine ready for EAC: every fact faked, so the check passes everywhere.
echo 2 > "$M/tpm_version_major"
mkdir -p "$M/iommu/dmar0" "$M/efi" "$M/module/nvidia" "$M/module/ext4"
echo 'none [integrity] confidentiality' > "$M/lockdown"
echo 1 > "$M/kexec_load_disabled"
echo 'lockdown,capability,yama,selinux,bpf,landlock' > "$M/lsm"
echo 4096 > "$M/tainted"
echo O > "$M/module/nvidia/taint"; : > "$M/module/ext4/taint"
printf '%s\n' "$FULL" > "$M/cmdline"
echo boot-H > "$M/boot_id"
echo 620.85.02 > "$T/nvidia_version"
cat > "$T/healthy.sh" <<'EOF'
mokutil() {
  case $1 in
    --sb-state) echo "SecureBoot enabled" ;;
    --list-enrolled) printf '[key 1]\n  Subject: O=Universal Blue, OU=kernel signing, CN=ublue kernel\n' ;;
    --test-key) echo "is already enrolled"; return 1 ;;
  esac
}
rpm() { [[ $* == "-E %fedora" ]] && echo 45; return 1; }
modprobe() { [[ ${1:-} == -c ]] && printf 'blacklist nouveau\nblacklist nova_core\n'; }
module_signer() { [[ $1 == nvidia ]] && echo "ublue kernel"; }
systemctl() { [[ $1 == is-enabled ]] && echo disabled; return 1; }
EOF
sn "$T/healthy.sh" check --json
expect "ready machine: check exits 0" test "$RC" = 0
expect "ready machine: overall pass" test "$(jqv .overall)" = pass
expect "ready machine: every check passes" test "$(statuses)" = "secure_boot=pass,tpm=pass,iommu=pass,lockdown=pass,kexec=pass,bpf_lsm=pass,unsigned_modules=pass,module_signer=pass,foreign_mok=pass,akmod_installed=pass,gpu_blacklist=pass,kargs=pass,flatpak_runtime=pass"

# The IOMMU: Fedora leaves Intel's off until intel_iommu=on is there, so the folder is empty.
iommu_check() { sn "$T/healthy.sh" check --json; jqv '.checks[]|select(.id=="iommu")|.status + ": " + (.fix_hint // "")'; }
IOMMU_FIRMWARE="fail: Enable SVM/IOMMU (AMD) or VT-d (Intel) in your firmware settings."
rmdir "$M/iommu/dmar0"
expect "no IOMMU at all: a firmware problem" test "$(iommu_check)" = "$IOMMU_FIRMWARE"
printf '%s\n' "${FULL/ intel_iommu=on/}" > "$M/cmdline"
expect "no IOMMU at all, before the kernel arguments: a firmware problem (AMD too)" test "$(iommu_check)" = "$IOMMU_FIRMWARE"
: > "$M/DMAR"
expect "Intel IOMMU not turned on yet: the kernel arguments fix it, not the firmware" test "$(iommu_check)" = "warn: sudo nv-guardian-cli kargs --apply, then restart"
sn "$T/healthy.sh" check --json
expect "... and the kernel arguments are what fails" test "$RC $(jqv '[.checks[]|select(.status=="fail")|.id]|join(",")')" = "30 kargs"
printf '%s\n' "$FULL" > "$M/cmdline"
expect "Intel IOMMU still off with intel_iommu=on: a firmware problem" test "$(iommu_check)" = "$IOMMU_FIRMWARE"
mkdir "$M/iommu/dmar0"
expect "Intel IOMMU on: passes" test "$(iommu_check)" = "pass: "
rm "$M/DMAR"

echo 8192 > "$M/tainted"
sn "$T/healthy.sh" check --json
expect "taint flag E: unsigned_modules fails" test "$(jqv '.checks[]|select(.id=="unsigned_modules")|.status')" = fail
echo 4096 > "$M/tainted"

sn "$T/healthy.sh" status --json
expect "status --json is valid JSON" json_ok
expect "status --json has the planned fields" jq -e 'has("ublue_key_enrolled") and has("akmods_mok_enrolled") and has("secure_boot") and has("reboot_required") and has("module_signer")' <<<"$OUT"
expect "status: facts come from the fake machine" test "$(jqv '[.running_kernel,.loaded_driver,.module_signer,.boot_id,(.secure_boot|tostring),(.ublue_key_enrolled|tostring),.fedora_release]|join(" ")')" = "7.3.6-300.fc45.x86_64 620.85.02 ublue kernel boot-H true true 45"
expect "status: no NVIDIA packages or Flatpak runtimes" test "$(jqv '[.nvidia_gpu,.nvidia_packages,.flatpak_nvidia_runtimes]|map(tostring)|join(",")')" = "null,false,false"
printf 'source "$SN_T/healthy.sh"\nlspci() { echo "01:00.0 VGA compatible controller: NVIDIA"; }\nrpm() { [[ $1 == -qa ]] && echo nvidia-driver; return 0; }\n' > "$T/withgpu.sh"
sn "$T/withgpu.sh" status --json
expect "status: NVIDIA card and packages reported" test "$(jqv '[.nvidia_gpu,.nvidia_packages]|map(tostring)|join(",")')" = "true,true"

# Queued requests are root-only (0600): what status says without root.
GUID=605dab50-e046-4300-abb6-3dd810dd8b23
cat > "$T/hidden.sh" <<'EOF'
source "$SN_T/healthy.sh"
mokutil() { [[ $1 == --sb-state ]] && echo "SecureBoot enabled"; return 0; }
mok_request_hidden() { [[ -e $EFI_DIR/efivars/$1-$MOK_GUID ]]; }   # as for a normal user
EOF
pend() { jqv '[.ublue_key_pending,.mok_delete_pending]|map(tostring)|join(",")'; }
mkdir -p "$M/efi/efivars" "$T/state"; rm -f "$T/state/requests"
sn "$T/hidden.sh" status --json
expect "no root, nothing queued: not pending" test "$(pend)" = "false,false"
: > "$M/efi/efivars/MokNew-$GUID"; : > "$M/efi/efivars/MokDel-$GUID"
sn "$T/hidden.sh" status --json
expect "no root, queued by something else: unknown" test "$(pend)" = "null,null"
printf 'ENROLL=boot-H\nDELETE=boot-H\n' > "$T/state/requests"
sn "$T/hidden.sh" status --json
expect "no root, queued by us in this boot: pending" test "$(pend)" = "true,true"
printf 'ENROLL=boot-G\nENROLL_AKMODS=boot-H\n' > "$T/state/requests"
sn "$T/hidden.sh" status --json
expect "no root, only the akmods key queued in this boot: unknown" test "$(pend)" = "null,null"
rm -rf "$M/efi/efivars" "$T/state/requests"
printf 'TEST_NO_GPU=1\n' > "$M/nv-guardian.conf"
sn "$T/healthy.sh" status --json
expect "settings file comes from the fake machine" test "$(jqv .test_no_gpu)" = true
printf 'source "$SN_T/healthy.sh"\nNVIDIA_VERSION_FILE="$SN_T/smi_version"\nnvidia-smi() { return 9; }\n' > "$T/smi.sh"
rm -f "$T/smi_version"; sn "$T/smi.sh" status --json
expect "no driver loaded: not a driver/library mismatch" test "$(jqv .driver_library_mismatch)" = false
echo 620.85.02 > "$T/smi_version"; sn "$T/smi.sh" status --json
expect "driver loaded, nvidia-smi fails: mismatch" test "$(jqv .driver_library_mismatch)" = true
rm -f "$M/nv-guardian.conf"
sn - kargs --json
expect "kargs --json on the fake machine: all present" test "$(jqv '.running_missing|length')" = 0

# ---------------------------------------------------------------------------
echo "# the checks before an update, with Fedora's own os-release (most tests stub them)"
# Sourcing it sets NAME, VERSION, ID and more, so none of them may be read-only in the script.
cat > "$M/os-release" <<'EOF'
NAME="Fedora Linux"
VERSION="45 (KDE Plasma Desktop Edition)"
RELEASE_TYPE=stable
ID=fedora
VERSION_ID=45
VERSION_CODENAME=""
PRETTY_NAME="Fedora Linux 45 (KDE Plasma Desktop Edition)"
ANSI_COLOR="0;38;2;60;110;180"
LOGO=fedora-logo-icon
CPE_NAME="cpe:/o:fedoraproject:fedora:45"
DEFAULT_HOSTNAME="fedora"
HOME_URL="https://fedoraproject.org/"
SUPPORT_END=2027-12-08
VARIANT="KDE Plasma Desktop Edition"
VARIANT_ID=kde
EOF
cat > "$T/preflight.sh" <<'EOF'
need_root() { :; }
rpm() { :; }; rpmkeys() { :; }; rpm2cpio() { :; }; cpio() { :; }; tar() { :; }; dnf() { :; }
grubby() { :; }; mokutil() { :; }; modinfo() { :; }; curl() { :; }
need_nvidia_gpu() { echo "checks passed"; exit 0; }
EOF
sn "$T/preflight.sh" update
expect "Fedora is recognized" test "$RC:$OUT:$ERR" = "0:checks passed:"
sed -i 's/^ID=.*/ID=debian/' "$M/os-release"; sn "$T/preflight.sh" update
expect "another system is refused by name" grep -q 'for Fedora (found: debian)' <<<"$ERR"
rm -f "$M/os-release"

# ---------------------------------------------------------------------------
echo "# a reader that stops early isn't an error"
cat > "$T/pipes.sh" <<'EOF'
rpm2cpio() { echo archive; sleep 0.3; seq 100000; }                # still writing after the archive's end
cpio() { local l; IFS= read -r l; echo "$l" > "$SN_T/unpacked"; [[ ! -e $SN_T/bad-archive ]]; }
grubby() { echo 'args="a nvidia-drm.modeset=1"'; sleep 0.3; seq 100000; }
main() {
  if unpack_rpm x.rpm ./y; then echo unpacked; else echo "can't unpack"; fi
  if kernel_args_have 7.3.7 nvidia-drm.modeset=1; then echo there; fi
  if kernel_args_have 7.3.7 nvidia-drm.fbdev=1; then echo wrong; fi
}
EOF
sn "$T/pipes.sh"
expect "a package is unpacked though cpio stops reading first" test "$RC:$(cat "$T/unpacked"):$(head -n1 <<<"$OUT")" = "0:archive:unpacked"
expect "a startup setting is found though there's more to read" test "$(sed -n '2,$p' <<<"$OUT")" = there
: > "$T/bad-archive"; sn "$T/pipes.sh"; rm -f "$T/bad-archive"
expect "a package that can't be unpacked is still an error" test "$(head -n1 <<<"$OUT")" = "can't unpack"

# ---------------------------------------------------------------------------
echo "# nothing outside the fake machine was used"
expect "no command ran that the tests didn't stub" test ! -s "$T/unexpected-commands"
if [[ -s $T/unexpected-commands ]]; then sort "$T/unexpected-commands" | uniq -c | sed 's/^/     /'; fi

echo
echo "$PASSED passed, $FAILED failed"
(( FAILED == 0 ))
