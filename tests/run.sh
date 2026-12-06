#!/usr/bin/env bash
# Offline tests for signed-nvidia. No root, no network, no changes outside a
# temp dir: root-only and network commands are replaced with stubs.
# Needs: bash, jq, openssl.
# shellcheck disable=SC2016  # the bash -c snippets take their values as $1.. on purpose
set -uo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPT="$HERE/../signed-nvidia"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export SN_T="$T"

for cmd in jq openssl; do
  command -v "$cmd" >/dev/null || { echo "missing $cmd" >&2; exit 2; }
done

PASSED=0 FAILED=0
ok()  { PASSED=$((PASSED + 1)); printf 'ok   %s\n' "$1"; }
bad() {
  FAILED=$((FAILED + 1)); printf 'FAIL %s\n' "$1"
  printf '     rc=%s\n     stdout: %s\n     stderr: %s\n' "$RC" "${OUT:0:400}" "${ERR:0:400}"
}
expect() { local name=$1; shift; if "$@" >/dev/null; then ok "$name"; else bad "$name"; fi; }

# sn <stubs-file|-> <args...>   -> OUT, ERR, RC
sn() {
  local stubs=$1; shift
  [[ $stubs == - ]] && stubs=""
  RC=0
  OUT=$(SN_SCRIPT="$SCRIPT" SN_STUBS="$stubs" bash "$HERE/harness.sh" "$@" 2>"$T/stderr" <"${SN_STDIN:-/dev/null}") || RC=$?
  ERR=$(cat "$T/stderr")
}
json_ok() { jq -e . >/dev/null 2>&1 <<<"$OUT"; }
jqv() { jq -r "$1" <<<"$OUT"; }

# ---------------------------------------------------------------------------
# Common stubs: paths into the temp dir, no root, no system changes.
# ---------------------------------------------------------------------------
cat > "$T/common.sh" <<'EOF'
STATE_DIR="$SN_T/state"
LOCK_FILE="$SN_T/lock"
KEY_DIR="$SN_T/pki"
KEY_PATH="$SN_T/pki/key.der"
HASH_DIR="$SN_T"
REBOOT_FLAG="$SN_T/reboot-required"
DNF_CONF="$SN_T/dnf.conf"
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
sn - version;             expect "version prints" grep -q '^signed-nvidia [0-9]' <<<"$OUT"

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
resolve_image() { echo "error: podman pull failed" >&2; return 1; }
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
newest_installed_kernel() { echo 7.5.0-100.fc45.x86_64; }
EOF
rm -f "$T/state/available.state"
sn "$T/cu-older.sh" check-update --json
expect "image kernel older than installed: no update" test "$(jqv .update_available)" = false
expect "image kernel older: note explains" grep -q 'older than installed' <<<"$(jqv .note)"

rm -f "$T/state/available.state" "$AV"
sn "$T/cu.sh" check-update --dry-run --json
expect "dry run writes nothing" test ! -e "$AV"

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
expect "setup: hash file wiped" bash -c '! ls "$1"/signed-nvidia-hash.* >/dev/null 2>&1' _ "$T"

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

# ---------------------------------------------------------------------------
echo "# competing GPU drivers (gpu_blacklist)"
cat > "$T/bl.sh" <<'EOF'
modprobe_config() { cat "$SN_T/modprobe_c"; }
module_loaded() { grep -qx "$1" "$SN_T/loaded" 2>/dev/null; }
EOF
gpu_check() { jq -r '.checks[] | select(.id=="gpu_blacklist") | .status' <<<"$OUT"; }
printf 'blacklist nouveau\nblacklist nova_core\noptions nvidia NVreg_EnableS0ixPowerManagement=1\n' > "$T/modprobe_c"; : > "$T/loaded"
sn "$T/bl.sh" check --json
expect "both blacklisted, none loaded: pass" test "$(gpu_check)" = pass
printf 'blacklist nouveau\n' > "$T/modprobe_c"
sn "$T/bl.sh" check --json
expect "nova_core not blacklisted: warn" test "$(gpu_check)" = warn
echo nouveau > "$T/loaded"
sn "$T/bl.sh" check --json
expect "nouveau loaded: fail" test "$(gpu_check)" = fail
expect "nouveau loaded: check exits 30" test "$RC" = 30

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
OLD_TOOL_OVERRIDE="$SN_T/override.repo"
installed_kmod_info() { INST_DRIVER=620.85.02 INST_KERNEL=7.3.6-300.fc45.x86_64 INST_SIGNER="${SN_INST_SIGNER-ublue kernel}"; }
module_signer() { echo "${SN_RUN_SIGNER-ublue kernel}"; }
collect_mok_facts() { UB_ENROLLED=${SN_UB_ENROLLED-1}; }
unit_state() { if [[ $1 == "$CHECK_TIMER" ]]; then cat "$SN_T/timer_state"; else echo enabled; fi; }
systemctl() {
  echo "systemctl $*" >> "$SN_T/systemctl_calls"
  if [[ $1 == list-unit-files ]]; then [[ -e $SN_T/old_timer ]] && echo "$2 enabled"; return 0; fi
  return 0
}
EOF
adopt_reset() {
  rm -rf "${T:?}/state" "${T:?}/systemctl_calls" "${T:?}/override.repo" "${T:?}/old_timer"
  printf '[main]\ngpgcheck=True\n' > "$T/dnf.conf"
  echo "${1:-disabled}" > "$T/timer_state"
}
calls() { cat "$T/systemctl_calls" 2>/dev/null || true; }

adopt_reset disabled; echo "[x]" > "$T/override.repo"; touch "$T/old_timer"
sn "$T/adopt.sh" adopt
expect "adopt (fortnite-on-linux): exit 0" test "$RC" = 0
expect "adopt: fortnite timer disabled" grep -q 'disable --now fortnite-on-linux-update.timer' <<<"$(calls)"
expect "adopt: fortnite override moved aside" test ! -e "$T/override.repo" -a -e "$T/state/80-fortnite-on-linux.repo.bak"
expect "adopt: packages held in dnf.conf" grep -q 'managed block' "$T/dnf.conf"
expect "adopt: state records the installed kernel" grep -qx 'KVER=7.3.6-300.fc45.x86_64' "$T/state/state"
expect "adopt: state records the installed driver" grep -qx 'DRIVER_VER=620.85.02' "$T/state/state"
expect "adopt: daily check turned on" grep -q 'enable --now signed-nvidia-check.timer' <<<"$(calls)"

adopt_reset enabled
sn "$T/adopt.sh" adopt --no-timer
expect "adopt --no-timer: exit 0" test "$RC" = 0
expect "adopt --no-timer: daily check turned off" grep -q 'disable --now signed-nvidia-check.timer' <<<"$(calls)"
expect "adopt --no-timer: never enables it" bash -c '! grep -q "enable --now signed-nvidia-check" <<<"$1"' _ "$(calls)"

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
dnf_effective() {  # what dnf itself makes of $T/dnf.conf (empty install root, no root needed)
  local root; root=$(mktemp -d "$T/root.XXXX")
  dnf --installroot="$root" --config="$T/dnf.conf" --dump-main-config 2>/dev/null | sed -n 's/^excludepkgs = //p'
}
have_dnf=0; command -v dnf >/dev/null && have_dnf=1

# 1. No exclude line at all.
excl_case none '[main]\ngpgcheck=True\n'
sn "$T/excl.sh" write_excludes
expect "no exclude line: block added" test "$RC" = 0 -a "$(merged_line | cut -c1-7)" = "kernel "
sn "$T/excl.sh" remove_excludes
expect "no exclude line: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"
expect "no exclude line: restore leaves no exclude line" bash -c '! grep -Eq "exclude" "$1"' _ "$T/dnf.conf"
expect "no exclude line: state cleaned up" test ! -e "$T/state/dnf-excludes"

# 2. exclude=cockpit* (CrowOfTheNorth's case).
excl_case cockpit '# see `man dnf.conf`\n\n[main]\nexclude=cockpit*\n'
sn "$T/excl.sh" write_excludes
expect "exclude=cockpit*: merge succeeds" test "$RC" = 0
expect "exclude=cockpit*: user entry first, then ours" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=cockpit* kernel kernel-core "* ]]' _ "$T/dnf.conf"
expect "exclude=cockpit*: no second exclude line" test "$(grep -Ec '^[[:space:]]*(exclude|excludepkgs)[[:space:]]*=' "$T/dnf.conf")" = 1
expect "exclude=cockpit*: original line saved verbatim" test "$(cat "$T/state/dnf-excludes/1")" = 'exclude=cockpit*'
if (( have_dnf )); then
  expect "exclude=cockpit*: dnf applies cockpit* and the hold" bash -c '[[ ,$1, == *,cockpit\*,* && ,$1, == *,kmod-nvidia\*,* ]]' _ "$(dnf_effective)"
fi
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
if (( have_dnf )); then
  expect "several lines: dnf sees a,b,c,d and the hold" bash -c '[[ ,$1, == *,a,b,c,d,kernel,* ]]' _ "$(dnf_effective)"
fi
sn "$T/excl.sh" remove_excludes
expect "several lines: restore is byte-exact" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# 5. An existing managed block from an earlier version (no saved state).
excl_case oldblock '[main]\n# >>> signed-nvidia managed block (do not edit) >>>\nexcludepkgs=kernel kernel-core\n# <<< signed-nvidia managed block <<<\ngpgcheck=True\n'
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
adopt_reset enabled; echo "[x]" > "$T/override.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$T/dnf.orig"
printf 'source "$SN_T/adopt.sh"\nsave_state() { echo "simulated failure" >&2; return 1; }\n' > "$T/adopt-fail.sh"
sn "$T/adopt-fail.sh" adopt
expect "rollback: adopt fails" test "$RC" = 1
expect "rollback: fortnite timer was disabled first" grep -q 'disable --now fortnite-on-linux-update.timer' <<<"$(calls)"
expect "rollback: fortnite timer re-enabled" bash -c 'grep -A99 "disable --now fortnite" <<<"$1" | grep -q "enable --now fortnite-on-linux-update.timer"' _ "$(calls)"
expect "rollback: dnf.conf back byte for byte" cmp -s "$T/dnf.conf" "$T/dnf.orig"
expect "rollback: override file back in place" test -e "$T/override.repo" -a ! -e "$T/state/80-fortnite-on-linux.repo.bak"
expect "rollback: no merge state left" test ! -e "$T/state/dnf-excludes"
expect "rollback: says what it undid" grep -q 'undone: turned fortnite-on-linux' <<<"$OUT"

# A check that fails before any change: nothing is touched at all.
adopt_reset enabled; echo "[x]" > "$T/override.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$T/dnf.orig"
printf 'source "$SN_T/adopt.sh"\nexcludes_validate() { die "simulated: dnf rejects it"; }\n' > "$T/adopt-bad.sh"
sn "$T/adopt-bad.sh" adopt
expect "check fails first: adopt fails" test "$RC" = 1
expect "check fails first: fortnite timer never touched" bash -c '! grep -q "disable --now fortnite" <<<"$1"' _ "$(calls)"
expect "check fails first: dnf.conf unchanged" cmp -s "$T/dnf.conf" "$T/dnf.orig"

# CrowOfTheNorth's machine: exclude=cockpit*, fortnite-on-linux override, other override files left alone.
adopt_reset enabled; echo "[x]" > "$T/override.repo"; touch "$T/old_timer"
printf '[main]\nexclude=cockpit*\n' > "$T/dnf.conf"; cp "$T/dnf.conf" "$T/dnf.orig"
mkdir -p "$T/overrides"; echo "[y]" > "$T/overrides/99-config_manager.repo"
sn "$T/adopt.sh" adopt
expect "adopt with exclude=cockpit*: exit 0" test "$RC" = 0
expect "adopt with exclude=cockpit*: merged" bash -c '[[ $(grep -E "^excludepkgs=" "$1") == "excludepkgs=cockpit* kernel "* ]]' _ "$T/dnf.conf"
expect "adopt: other override files untouched" test "$(cat "$T/overrides/99-config_manager.repo")" = "[y]"

# The merged excludes are written (and announced) once per adopt.
adopt_reset enabled; echo "[x]" > "$T/override.repo"; touch "$T/old_timer"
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
OLD_TOOL_OVERRIDE="$SN_T/override.repo"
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
  rm -rf "${T:?}/old" "${T:?}/state" "${T:?}/override.repo" "${T:?}/old_timer_on" "${T:?}/reload_fails" "${T:?}/systemctl_calls"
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

old_reset; echo "[x]" > "$T/override.repo"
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

# ---------------------------------------------------------------------------
echo "# restore --password-stdin"
sn - restore --password-stdin
expect "restore --password-stdin without --yes: usage error" test "$RC" = 2
cat > "$T/restore.sh" <<'EOF'
source "$SN_T/common.sh"
dnf() { [[ $1 == repolist ]] && echo "rpmfusion-nonfree  RPM Fusion"; return 0; }
rpm() { return 0; }
kmodgenca() { :; }
akmods() { :; }
systemctl() { :; }
mokutil() {
  case $1 in
    --generate-hash) local p; IFS= read -r p; openssl passwd -6 -stdin <<<"$p" ;;
    --test-key) echo "not enrolled" ;;
    *) echo "mokutil $*" >> "$SN_T/mokutil_calls" ;;
  esac
}
EOF
printf '[main]\ngpgcheck=True\n' > "$T/dnf.conf"
SN_STDIN="$T/pw" sn "$T/restore.sh" restore --dry-run --yes --password-stdin
expect "restore dry-run: exit 0" test "$RC" = 0
expect "restore: akmods key queued with a hash file (no prompt)" grep -q -- '\[dry-run\] mokutil --import .*public_key.der --hash-file ' <<<"$OUT"
expect "restore: password never printed" bash -c '! grep -qF "$1" <<<"$2$3"' _ "$PW" "$OUT" "$ERR"
expect "restore: hash file wiped" bash -c '! ls "$1"/signed-nvidia-hash.* >/dev/null 2>&1' _ "$T"

# ---------------------------------------------------------------------------
echo "# read-only commands on this machine (no stubs)"
sn - status --json
expect "status --json is valid JSON" json_ok
expect "status --json exit 0 or 20" test "$RC" = 0 -o "$RC" = 20
expect "status --json has the planned fields" jq -e 'has("ublue_key_enrolled") and has("akmods_mok_enrolled") and has("secure_boot") and has("reboot_required") and has("module_signer")' <<<"$OUT"
sn - check --json
expect "check --json is valid JSON" json_ok
expect "check --json exit 0 or 30" test "$RC" = 0 -o "$RC" = 30
expect "check --json has the stable ids" test "$(jqv '[.checks[].id]|join(",")')" = "secure_boot,tpm,iommu,lockdown,kexec,bpf_lsm,unsigned_modules,module_signer,foreign_mok,akmod_installed,gpu_blacklist,kargs"
sn - kargs --json
expect "kargs --json is valid JSON" json_ok

echo
echo "$PASSED passed, $FAILED failed"
(( FAILED == 0 ))
