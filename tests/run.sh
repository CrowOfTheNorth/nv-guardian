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
main() { PROGRESS=1; progress 4 8 "Installing the kernel and driver packages"; }
EOF
sn "$T/progress.sh"
expect "progress line format" test "$OUT" = "@@PROGRESS 4 8 Installing the kernel and driver packages"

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
