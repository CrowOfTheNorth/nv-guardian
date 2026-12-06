# signed-nvidia

Play **Easy Anti-Cheat Linux v2** games like Fortnite on **Fedora Workstation with an NVIDIA GPU**, with Secure Boot on.

## The problem

EAC Linux v2 requires every kernel module to be signed by a well-known key, and it rejects any self-enrolled Machine Owner Key (MOK). The usual Fedora NVIDIA setup (RPM Fusion `akmod-nvidia`) builds the driver on your machine and signs it with a MOK you created, so EAC refuses to start.

## The fix

[Universal Blue](https://github.com/ublue-os/akmods) (the people behind Bazzite, Bluefin and Aurora) publishes prebuilt NVIDIA open-kernel-module drivers signed with *their* key, which is one of the keys Epic accepts. `signed-nvidia` installs that driver on regular Fedora, keeps the Fedora kernel matched to it, and holds both back from normal updates so they never get out of step.

## Requirements

- Fedora Workstation or a Fedora spin (KDE, etc.), x86_64. Not Atomic editions; use Bazzite/Aurora there.
- NVIDIA GTX 16xx / RTX 20xx or newer (the open kernel modules need Turing or later).
- UEFI Secure Boot, TPM 2.0, IOMMU enabled in firmware.
- Epic's kernel arguments applied (see Epic's EAC player guide).

## Install

```bash
git clone https://github.com/CrowOfTheNorth/signed-nvidia
cd signed-nvidia
sudo make install
```

## Use

```bash
signed-nvidia check                 # what's stopping EAC right now? (no root needed)
signed-nvidia kargs                 # are Epic's kernel arguments set?
sudo signed-nvidia kargs --apply    # add them to every boot entry, then reboot
sudo signed-nvidia setup            # verify + queue the Universal Blue key, then reboot and enroll it
sudo signed-nvidia update --dry-run # preview: kernel, driver, packages; changes nothing
sudo signed-nvidia update           # switch / update; reboot when it says so
sudo signed-nvidia mok-cleanup      # queue removal of your old akmods MOK, then reboot
```

Already running the Universal Blue driver (for example from fortnite-on-linux)?
Nothing needs installing; let signed-nvidia take charge of it:

```bash
sudo signed-nvidia adopt            # take over from fortnite-on-linux, hold the packages,
                                    # record the driver, turn the daily check on
sudo signed-nvidia adopt --no-timer # same, with the daily check off
```

`adopt` never installs, removes or reboots anything. It refuses unless the
installed and running `nvidia` module are both signed by Universal Blue and
the Universal Blue key is enrolled.

Then keep it current. The daily timer only *checks*; it never installs:

```bash
sudo signed-nvidia timer on         # daily check-update, results in /var/lib/signed-nvidia/available.json
sudo signed-nvidia check-update     # check now
sudo signed-nvidia update           # install when you're ready
signed-nvidia status
```

If you really want unattended installs, `sudo make install-auto-update` adds an
optional `signed-nvidia-update.timer` that runs `update --auto`. It's not
installed by default.

### Coming from deandark's `fortnite-on-linux`

`setup` detects it, disables its timer and moves its dnf override aside, so the two tools don't fight. Your enrolled Universal Blue key and installed driver are reused.

Its script and systemd units stay installed (just switched off). Once `adopt`
has taken over, you can delete them:

```bash
sudo signed-nvidia remove-fortnite-on-linux
```

This removes only `/usr/local/sbin/fortnite-on-linux` and its two unit files
in `/etc/systemd/system` (each checked to really be the old tool's), then runs
`systemctl daemon-reload`. The backup of its dnf override stays in
`/var/lib/signed-nvidia/`, and its own data in `/var/lib/fortnite-on-linux` is
left alone. If anything fails, the removed files are put back.

### Going back

```bash
sudo signed-nvidia restore   # RPM Fusion akmods driver, normal updates resume
```

`restore` re-enrolls RPM Fusion's akmods key if needed, which asks for a
one-time password for the blue screen at the next boot. NV Guardian passes it
with `--password-stdin --yes`.

### Your own dnf excludes

dnf only honours one `exclude`/`excludepkgs` value per key in `[main]` (a
repeated key replaces the earlier one), so `signed-nvidia` merges instead of
adding a second line. If `[main]` already has `exclude=` or `excludepkgs=`
(either spelling, commas or spaces, several lines, indented continuations):

- your entries come first on one `excludepkgs=` line inside the managed
  block, in your order, and the kernel/NVIDIA packages are added after them;
- your original line(s) are saved byte for byte in
  `/var/lib/signed-nvidia/dnf-excludes/` (a later line's place is marked
  with a one-line comment);
- running it again changes nothing; if you edit your entries on that line
  (or add a new exclude line), they're kept the next time it's rewritten;
- `restore` puts your original line(s) back exactly. If you changed your
  entries in the meantime, it writes your current ones back instead (with
  your original key) and says so. With no line of your own, no exclude line
  is left.

Before anything changes, the merged file is checked with dnf itself
(`dnf --dump-main-config` in an empty install root). `adopt` and `setup`
are all-or-nothing: every check runs first, and if a step still fails
afterwards, the changes already made (fortnite-on-linux's timer, `dnf.conf`,
its override file, the saved state, the daily check) are undone, and the
output says what was put back. Other files in `/etc/dnf/repos.override.d/`
are never touched; only `80-fortnite-on-linux.repo` is moved aside.

## What it does differently

| | |
|---|---|
| **Checks before it trusts** | Pins the Universal Blue key by SHA-256, verifies the container image with cosign when available (`VERIFY_IMAGE=require` to enforce), and refuses any `nvidia.ko` not signed by Universal Blue, both before and after install. |
| **Only touches the kernel and driver** | Doesn't run a full-system `dnf upgrade` unattended. Everything else keeps updating through Discover / `dnf` as normal. |
| **Discover-safe hold** | Writes the hold into `/etc/dnf/dnf.conf`, which both dnf5 and PackageKit read, rather than a dnf5-only override file. Your own `exclude=`/`excludepkgs=` entries are merged in, never dropped (see "Your own dnf excludes"). `sudo signed-nvidia doctor` checks that dnf and Discover both see the full list. |
| **Never leaves you without a driver** | New packages are installed in one transaction before RPM Fusion leftovers are removed; if anything fails, the GRUB default goes back to your previous kernel. |
| **Keeps EAC kernel args** | If `lockdown=integrity` etc. didn't carry over to the new kernel's boot entry, it adds them. |
| **Checks, never surprises** | The daily timer only checks for updates; installing is always your call. |
| **Tells you when to reboot** | Desktop notification after an update, plus `status` shows a pending reboot or a driver/library mismatch. |
| **`check` command** | Full EAC v2 readiness report: Secure Boot, TPM, IOMMU, lockdown, BPF LSM, unsigned modules, out-of-tree module signers, any MOK Epic won't accept, and whether nouveau/nova_core are blacklisted so they can't grab the GPU first. Works without root. |
| **Dry run** | `--dry-run` resolves the real transaction without installing anything. |

## Configuration

Optional `/etc/signed-nvidia.conf`:

```bash
VERIFY_IMAGE=require   # warn (default) | require | off
NOTIFY=0               # no desktop notifications
EAC_ARGS=(lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0 intel_iommu=on)
```

`EAC_ARGS` is what `kargs` checks and applies. The default follows Epic's published
requirements (lockdown in integrity mode and kexec disabled, both at boot; IOMMU on
with passthrough off) and a known-good Fedora 45 setup.

## For front ends (machine-readable output)

These are meant for a GUI such as NVIDIA Guardian. With `--json`, stdout carries only
one JSON object; human messages go to stderr.

| Command | Root? | Output |
|---|---|---|
| `status --json` | no | `running_kernel`, `loaded_driver`, `module_signer`, `installed_kmod{driver,kernel,signer}`, `managed_kernel`, `managed_driver`, `image_digest`, `last_update`, `reboot_required`, `kernel_mismatch`, `driver_library_mismatch`, `check_timer`, `auto_update_timer`, `update_hold`, `secure_boot`, `ublue_key_enrolled`, `ublue_key_pending`, `akmods_mok_enrolled`, `foreign_moks[]`, `mok_delete_pending`, `akmod_installed`, `fortnite_on_linux`. Fields that can't be read are `null`. |
| `check --json` | no | `overall` (`pass`/`warn`/`fail`), `fails`, `warns`, `checks[]` of `{id, status, message, fix_hint}`. Stable ids: `secure_boot`, `tpm`, `iommu`, `lockdown`, `kexec`, `bpf_lsm`, `unsigned_modules`, `module_signer`, `foreign_mok`, `akmod_installed`, `gpu_blacklist`, `kargs`. |
| `check-update --json` | yes | Same object it writes to `/var/lib/signed-nvidia/available.json` (mode 0644): `checked_at`, `last_success_at`, `update_available`, `current_driver`, `current_kernel`, `available_driver`, `available_kernel`, `available_digest`, `image`, `held_since`, `held_days`, `note`, `error`. |
| `kargs --json` | no (root shows every boot entry) | `required[]`, `running_missing[]`, `kernels[]` of `{kernel, missing[]}` or `null`, `boot_entries_ok`, `reboot_required`, `applied`. |
| `mok-cleanup --json` | no | `delete[]` and `keep[]` of `{subject, sha1}`, `delete_pending`. Lists only; never deletes. |

`check-update` compares the registry digest with `skopeo inspect` first and only pulls
the image when it changed. It reports an update only when a Universal Blue-signed
driver is installed and the image has a different driver or kernel. On a network error
it records `error` and keeps the last good values. It never makes up a version.
`held_days` counts days since an update first became available without being installed.

`status --json` also reports `boot_id` (this boot) and `requested_in_boot`
(`enroll`, `delete`, `kargs`): the boot in which `setup`, `mok-cleanup` or
`kargs --apply` last queued its change. Same boot → reboot to finish;
different boot and still not done → the change didn't take (for example
the blue MOK screen was missed), so offer to try again. Stored in
`/var/lib/signed-nvidia/requests`.

`update --progress` adds lines like `@@PROGRESS 4 8 Installing the new kernel and driver`.
The message is shown to end users as is, so it uses plain words (no package or tool names).

`setup --password-stdin` and `mok-cleanup --password-stdin --yes` read the one-time
MOK password (8–256 characters) from stdin, hash it with `mokutil --generate-hash` (also
via stdin) into a private temp file, pass it with `--hash-file`, and wipe it. The
password never appears on a command line.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | error |
| 2 | usage error |
| 10 | update available (`check-update`) |
| 20 | done, reboot required (`update`, `setup`, `mok-cleanup`, `kargs`, `status`) |
| 30 | setup incomplete (`check`, `kargs`, `mok-cleanup --json`) |

## Development

```bash
make lint   # shellcheck + bash -n
make test   # offline tests: no root, no network, no system changes (needs jq, openssl)
```

## Caveats

- Kernel updates arrive when Universal Blue builds for them, usually within days of Fedora.
- This is a community workaround, not supported by Fedora, RPM Fusion, Universal Blue or Epic. The long-term fix is NVIDIA's in-kernel Nova driver, which Fedora will sign like any other module.
- Use it at your own risk. Keep `restore` in mind and read `--dry-run` output before the first switch.

## Credits

The idea of using Universal Blue's signed modules on stock Fedora came from the community. AmilieFOSS and deandark ([FortniteOnLinux](https://deandark.me/FortniteOnLinux/)) published the first scripts. This is an independent implementation. Drivers and signing by [Universal Blue](https://universal-blue.org/); `nvidia-driver-selinux` from [negativo17](https://negativo17.org/).

## License

MIT
