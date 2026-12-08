# nv-guardian-cli

Play **Easy Anti-Cheat Linux v2** games like Fortnite on **Fedora Workstation with an NVIDIA GPU**, with Secure Boot on.

## The problem

EAC Linux v2 requires every kernel module to be signed by a well-known key, and it rejects any self-enrolled Machine Owner Key (MOK). The usual Fedora NVIDIA setup (RPM Fusion `akmod-nvidia`) builds the driver on your machine and signs it with a MOK you created, so EAC refuses to start.

## The fix

[Universal Blue](https://github.com/ublue-os/akmods) (the people behind Bazzite, Bluefin and Aurora) publishes prebuilt NVIDIA open-kernel-module drivers signed with *their* key, which is one of the keys Epic accepts. `nv-guardian-cli` installs that driver on regular Fedora, keeps the Fedora kernel matched to it, and holds both back from normal updates so they never get out of step.

## Requirements

- Fedora Workstation or a Fedora spin (KDE, etc.), x86_64. Not Atomic editions; use Bazzite/Aurora there.
- NVIDIA GTX 16xx / RTX 20xx or newer (the open kernel modules need Turing or later).
- UEFI Secure Boot, TPM 2.0, IOMMU enabled in firmware.
- Epic's kernel arguments applied (see Epic's EAC player guide).

## Install

From a checkout (installs to `/usr/local/sbin` and `/etc/systemd/system`):

```bash
git clone https://github.com/CrowOfTheNorth/nv-guardian
cd nv-guardian/backend
sudo make install
```

Most people get it as part of the **nv-guardian** RPM, which contains both NV
Guardian and this tool. The RPM installs the script
as `/usr/bin/nv-guardian-cli`, the daily check timer (off until setup turns it
on) and `nv-guardian-flatpak.service` (off; an update that
leaves Flatpak work for after the restart turns it on).

## Use

```bash
nv-guardian-cli check                 # what's stopping EAC right now? (no root needed)
nv-guardian-cli kargs                 # are Epic's kernel arguments set?
sudo nv-guardian-cli kargs --apply    # add them to every boot entry, then restart
sudo nv-guardian-cli setup            # verify + queue the Universal Blue key, then restart and enroll it
sudo nv-guardian-cli update --dry-run # preview: kernel, driver, packages; changes nothing
sudo nv-guardian-cli update           # switch / update; restart when it says so
sudo nv-guardian-cli mok-cleanup      # queue removal of your old akmods MOK, then restart
```

Already running the Universal Blue driver (for example from fortnite-on-linux)?
Nothing needs installing; let nv-guardian-cli take charge of it:

```bash
sudo nv-guardian-cli adopt            # take over from fortnite-on-linux, hold the packages,
                                    # record the driver, turn the daily check on
sudo nv-guardian-cli adopt --no-timer # same, with the daily check off
```

`adopt` never installs, removes or reboots anything. It refuses unless the
installed and running `nvidia` module are both signed by Universal Blue and
the Universal Blue key is enrolled.

Then keep it current. The daily timer only *checks*; it never installs:

```bash
sudo nv-guardian-cli timer on         # daily check-update, results in /var/lib/nv-guardian/available.json
sudo nv-guardian-cli check-update     # check now
sudo nv-guardian-cli update           # install when you're ready
sudo nv-guardian-cli update --without-copy   # only if it says there's no way back (exit 51)
nv-guardian-cli status
```

If you really want unattended installs, `sudo make install-auto-update` adds an
optional `nv-guardian-update.timer` that runs `update --auto`. It's not
installed by default.

`make install` also installs `nv-guardian-flatpak.service`, a oneshot that is
only on while Flatpak work is queued for after a restart (see "Flatpak games"),
and `nv-guardian-recover.service`, which stays off except during an update (see
"When an update fails").

### Coming from deandark's `fortnite-on-linux`

`setup` detects it, disables its timer and moves its dnf override aside, so the two tools don't fight. Your enrolled Universal Blue key and installed driver are reused.

Its script and systemd units stay installed (just switched off). Once `adopt`
has taken over, you can delete them:

```bash
sudo nv-guardian-cli remove-fortnite-on-linux
```

This removes only `/usr/local/sbin/fortnite-on-linux`, its two unit files
in `/etc/systemd/system` (each checked to really be the old tool's) and its
data folder `/var/lib/fortnite-on-linux` (only if it is a plain root-owned
folder on the same filesystem, not a link or a separate mount), then runs
`systemctl daemon-reload`. The backup of its dnf override stays in
`/var/lib/nv-guardian/`. If anything fails, the removed files are put back.
`--dry-run` lists what would be removed.

### Coming from `nvidia-flatpak-sync`

`adopt` and `setup` also take over from
[nvidia-flatpak-sync](#credits): they turn off its boot service and move its
dnf hook (`/etc/dnf/libdnf5-plugins/actions.d/nvidia-flatpak-sync.actions`)
aside to `/var/lib/nv-guardian/`, all or nothing. After that,

```bash
sudo nv-guardian-cli remove-nvidia-flatpak-sync
```

deletes its script, service file and log (each checked to be its own).

### Flatpak games (Steam, Heroic, …)

Flatpak apps use their own copy of the NVIDIA user-space driver, a Flathub
runtime named after the driver version (`org.freedesktop.Platform.GL.nvidia-620-85-02`
and its 32-bit `GL32` twin). If it doesn't match the kernel driver, Flatpak
games can't use the GPU.

```bash
sudo nv-guardian-cli flatpak-sync          # match the runtimes to the running driver now
nv-guardian-cli check                      # the flatpak_runtime item says whether they match
```

- `update` runs `flatpak-sync --prepare <new version>` as its last step. After
  the restart, `nv-guardian-flatpak.service` runs `flatpak-sync --finish` once:
  it installs the runtimes for the driver that is actually loaded, then removes
  older ones. If the new driver didn't load (you booted an older kernel),
  nothing is installed or removed. `--prepare` turns the service on, and it goes off
  again once the work is done.
- Only the kinds you already have (`GL`, `GL32`) are installed, from the
  remote that already provides them (usually `flathub`), for the system
  installation and for each user's own installation.
- An old runtime is removed only after the new one of the same kind is
  installed. Other NVIDIA runtimes (for example `VAAPI.nvidia`) are never touched.
- `check-update` reports `flatpak_runtime_available` (true/false/null) for the
  new driver: false means Flathub hasn't published it yet. That's a warning,
  never a reason to block the update.
- `check` has a `flatpak_runtime` item that warns when the runtimes don't match.

### Going back

```bash
sudo nv-guardian-cli restore                # RPM Fusion akmods driver, normal updates resume
sudo nv-guardian-cli restore --to nouveau   # the open-source nouveau driver instead
sudo nv-guardian-cli remove-key             # optional: queue removal of the Universal Blue key
sudo nv-guardian-cli purge                  # remove nv-guardian-cli's own files and settings
```

The working driver, its module and the hold stay until the replacement is known
to work here.

`restore` (to RPM Fusion, the default; RPM Fusion nonfree must be enabled):

1. **Checks, changing nothing:** dnf plans the whole switch, removals and installs
   together, and rpm does a test run, which also finds files that two packages both
   contain. It stops (exit 47) on any conflict, if a package would go that doesn't
   need our driver, or if another kernel would come along.
2. **Builds RPM Fusion's module** for the kernel that starts by default, next to the
   signed driver: it installs the build tools and runs `akmodsbuild` as the `akmods`
   user. If that fails, the tools are removed again (exit 48).
3. **Queues RPM Fusion's akmods key** for the blue screen at the next boot, if it isn't
   enrolled yet. NV Guardian passes the one-time password with `--password-stdin --yes`.
4. **Switches in one dnf transaction**, with the finished module in it.
5. **Checks the result** (module, signature, nouveau off, startup image), and only then
   releases the hold.

If something fails after the switch, the hold stays and the output says exactly what is
installed (exit 44). `restore` again finishes it; `update` goes back to the signed
driver. After a failure before the switch, two harmless things can stay: the key pair in
`/etc/pki/akmods`, and RPM Fusion's package signing key, which dnf imports for the test run.

`restore --to nouveau` first makes sure the kernel has nouveau and does a test run
of the removal. Then it removes the NVIDIA packages, takes out the kernel
arguments that blacklist nouveau, rebuilds the startup images and removes
the Flatpak NVIDIA runtimes. Other arguments stay, such as `nvidia-drm.modeset=1` or
`modprobe.blacklist=nova_core`: the driver doesn't add those, so they're the user's own. (Going to RPM Fusion leaves them.) Exit codes 44, 47 and
48 mean the same as above.

Either way the dnf.conf hold is put back byte for byte, the timers are
turned off, and only then is the package protection (below) removed.

`remove-key` uses the same key check as `status`, and refuses while the
Universal Blue driver is installed. Run it before `purge`, which deletes the
certificate file it needs. Keeping the
key is harmless; removing it needs the blue screen at the next boot.

`purge` refuses until `restore` has finished. It removes the systemd units,
the key copy, the EAC kernel arguments that `kargs --apply` added (and only
those), `/var/lib/nv-guardian` and, for a `make install` copy, the script
itself. Each removed path is printed as `removed: <path>`.
`--put-back-old-tools` first moves fortnite-on-linux's and
nvidia-flatpak-sync's dnf files back.

### Package protection

While the Universal Blue driver is installed, nv-guardian-cli writes
`/etc/dnf/protected.d/nv-guardian.conf`, so `dnf remove nv-guardian` (or
removing it in Discover) is refused: removing the package without `restore`
would leave the driver held forever. `restore` removes that file as its very
last step, only after everything else succeeded.

### Your own dnf excludes

dnf only honours one `exclude`/`excludepkgs` value per key in `[main]` (a
repeated key replaces the earlier one), so `nv-guardian-cli` merges instead of
adding a second line. If `[main]` already has `exclude=` or `excludepkgs=`
(either spelling, commas or spaces, several lines, indented continuations):

- your entries come first on one `excludepkgs=` line inside the managed
  block, in your order, and the kernel/NVIDIA packages are added after them;
- your original line(s) are saved byte for byte in
  `/var/lib/nv-guardian/dnf-excludes/` (a later line's place is marked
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
output says what was put back. Every step of Setup that runs as root first turns
fortnite-on-linux's timer off and waits for an update that it has already started. Other files in `/etc/dnf/repos.override.d/`
are never touched; only fortnite-on-linux's own (by name, or because the file names that tool) is moved aside.

## What it does differently

| | |
|---|---|
| **Checks before it trusts** | Pins the Universal Blue key by SHA-256, only accepts a driver image with Universal Blue's cosign signature (the public key is built in; `skopeo` checks it, since Fedora doesn't package cosign; there's no way to turn this off), only installs kernel packages signed by Fedora, and refuses any `nvidia.ko` not signed by Universal Blue, both before and after install. |
| **Only touches the kernel and driver** | Doesn't run a full-system `dnf upgrade` unattended. Everything else keeps updating through Discover / `dnf` as normal. |
| **Discover-safe hold** | Writes the hold into `/etc/dnf/dnf.conf`, which both dnf5 and PackageKit read, rather than a dnf5-only override file. Your own `exclude=`/`excludepkgs=` entries are merged in, never dropped (see "Your own dnf excludes"). `sudo nv-guardian-cli doctor` checks that dnf and Discover both see the full list. |
| **Keeps a way back** | Before an update it makes sure there's a verified copy of the driver you have. If any step fails, or the power goes, that driver is put back and checked (see "When an update fails"). |
| **Keeps EAC kernel args** | If `lockdown=integrity` etc. didn't carry over to the new kernel's boot entry, it adds them. |
| **Checks, never surprises** | The daily timer only checks for updates; installing is always your call. |
| **Tells you when to restart** | Desktop notification after an update, plus `status` shows a pending restart or a driver/library mismatch. |
| **`check` command** | Full EAC v2 readiness report: Secure Boot, TPM, IOMMU, lockdown, BPF LSM, unsigned modules, out-of-tree module signers, any MOK Epic won't accept, and whether nouveau/nova_core are blacklisted so they can't grab the GPU first. Works without root. |
| **Dry run** | `--dry-run` resolves the real transaction without installing anything. |

## Configuration

Optional `/etc/nv-guardian.conf`:

```bash
NOTIFY=0               # no desktop notifications
EAC_ARGS=(lockdown=integrity sysctl.kernel.kexec_load_disabled=1 iommu.passthrough=0 intel_iommu=on)
TEST_NO_GPU=1          # test machines only: carry on without an NVIDIA GPU
```

`TEST_NO_GPU=1` is for trying setup in a virtual machine: the "no NVIDIA GPU
found" check only warns, and `status --json` reports `"test_no_gpu": true`
(NV Guardian then shows a TEST MODE tag). The driver itself can't load
without a GPU, so never set it on a real gaming machine.

`EAC_ARGS` is what `kargs` checks and applies. The default follows Epic's published
requirements (lockdown in integrity mode and kexec disabled, both at boot; IOMMU on
with passthrough off) and a known-good Fedora 45 setup.

## For front ends (machine-readable output)

These are meant for a GUI such as NVIDIA Guardian. With `--json`, stdout carries only
one JSON object; human messages go to stderr.

| Command | Root? | Output |
|---|---|---|
| `status --json` | no | `running_kernel`, `loaded_driver`, `module_signer`, `installed_kmod{driver,kernel,signer}`, `managed_kernel`, `managed_driver`, `image_digest`, `last_update`, `reboot_required`, `kernel_mismatch`, `driver_library_mismatch`, `check_timer`, `auto_update_timer`, `update_hold`, `secure_boot`, `ublue_key_enrolled`, `ublue_key_pending`, `akmods_mok_enrolled`, `foreign_moks[]`, `mok_delete_pending`, `akmod_installed`, `fortnite_on_linux`, `nvidia_flatpak_sync`, `old_tool_backups[]`, `old_tool_files{}` (per old tool, the files and units that would be removed), `protected`, `rpmfusion_enabled` (its non-free repo), `nvidia_gpu`, `nvidia_packages`, `flatpak_nvidia_runtimes`, `flatpak_sync_pending`, `recovery{result,at,left[]}` or `null`, `test_no_gpu`. Fields that can't be read are `null`. `kernel_mismatch`: the driver in charge, or the installed module, is for another kernel than the running or managed one. |
| `check --json` | no | `overall` (`pass`/`warn`/`fail`), `fails`, `warns`, `checks[]` of `{id, status, message, fix_hint}`. Stable ids: `secure_boot`, `tpm`, `iommu`, `lockdown`, `kexec`, `bpf_lsm`, `unsigned_modules`, `module_signer`, `foreign_mok`, `akmod_installed`, `gpu_blacklist`, `kargs`, `flatpak_runtime`. |
| `check-update --json` | yes | Same object it writes to `/var/lib/nv-guardian/available.json` (mode 0644): `checked_at`, `last_success_at`, `update_available`, `current_driver`, `current_kernel`, `available_driver`, `available_kernel`, `available_digest`, `image`, `held_since`, `held_days`, `kernel_available` (can the exact kernel be had? `null` = couldn't find out), `kernel_source` (`installed`, `repos`, `archive`, `koji`), `flatpak_runtime_available`, `note`, `unverified` (true: the image isn't signed with the Universal Blue key this version knows; `update_available` is then `null`), `error`. An update whose kernel can't be had is not reported as available. |
| `can-install --json` | no | `can_install` (true/false/null), `kernel`, `kernel_source`, `image`, `error`. A quick look at whether `update` could get the driver and its kernel now; downloads no packages. |
| `restore-preview [--to nouveau] --json` | no | `to`, `ok`, `removed` and `may_be_removed` (lists of `{name, summary}`), `error`. The packages `restore` would take along because they need the NVIDIA driver, from a dnf dry run. `may_be_removed` (RPM Fusion only): removed if RPM Fusion's driver can't replace what they need. No network, changes nothing. |
| `kargs --json` | no (root shows every boot entry) | `required[]`, `running_missing[]`, `kernels[]` of `{kernel, missing[]}` or `null`, `boot_entries_ok`, `reboot_required`, `applied`. |
| `flatpak-sync --json` | yes | `mode` (`now`/`prepare`/`finish`), `flatpak`, `installed[]`, `removed[]`, `failed[]`, `missing_on_remote[]`, `ok`. |
| `mok-cleanup --json` | no | `delete[]` and `keep[]` of `{subject, sha1}`, `delete_pending`. Each key in `delete[]` also has `needed_by[]`: programs, modules and kernels that would stop working without it. `mok-cleanup` refuses while there are any. Run it as root for a complete list. Lists only; never deletes. |

`check-update` compares the registry digest with `skopeo inspect` first and only pulls
the image when it changed. It reports an update only when a Universal Blue-signed
driver is installed and the image has a different driver or kernel. On a network error
it records `error` and keeps the last good values. It never makes up a version.
`held_days` counts days since an update first became available without being installed.
If another run is in progress (the daily check, say), `check-update` waits up to a
minute for it and then checks; if it's still going, it exits 50 and writes nothing. `update` waits the same way,
for up to 30 minutes (the longest the daily check may take), `adopt` for a minute and
`flatpak-sync` for 20 minutes.

`reboot_required` is true only from an install until the next restart. After a restart,
`loaded_driver: null` with an `installed_kmod` means that the driver didn't start (or
that there's no card, with `test_no_gpu`); another restart won't help by itself.
`driver_library_mismatch` is only ever true while a driver is loaded.
`flatpak_sync_pending` is cleared after the restart, by `nv-guardian-flatpak.service`,
once the runtimes match or if there are none.

`last_run` in `status --json` says how the last `update` went, for a front end that was
closed meanwhile: `result`, `kind` (`update`, or `install` for the first one), `started`,
`at` and `driver`; `null` if there was none. `result` is `running`, `unchanged` (stopped
before changing anything, or there was nothing to do), `installed`, `undone`, `failed`, or
`interrupted` (the process is gone, for example after a power cut; with a safety copy,
`recovery` then says more). Until the first change, `update` stops if nobody reads its
output any more. From step 6 on it carries on to the end, errors go to stdout like
everything else, and `/var/lib/nv-guardian/update.log` has the output from there on.

`status --json` also reports `boot_id` (this boot) and `requested_in_boot`
(`enroll`, `delete`, `kargs`, `updates`): the boot in which `setup`, `mok-cleanup`,
`kargs --apply` or `fedora-updates` last made its change. Same boot → restart to finish;
different boot and still not done → the change didn't take (for example
the blue MOK screen was missed), so offer to try again. Stored in
`/var/lib/nv-guardian/requests`.

`update --progress` and `restore --progress` add lines like `@@PROGRESS 4 10 Getting the matching Fedora kernel`.
The message is shown to end users as is, so it uses plain words (no package or tool names).
`@@PROGRESS-SKIP <step> <total> <message>` names a step that isn't needed (no old driver
to remove). After a tab it can say why: `no copy available` with `--without-copy`, also for a
step 4 that had already begun or ended. With `--progress`, `update` sends no desktop notification; that's up to the
front end. If an install or update fails part way, `@@PROGRESS-UNDO <step> <total> <message>` means that
the running step failed and is being undone. With exit code 44, each `@@LEFT <text>`
line names one thing that couldn't be put back or, for `restore`, says how the PC is now.
`@@BASIC-DRIVER` after them: there's no NVIDIA driver any more, and nouveau starts until the next `update`.
With exit code 52, each names a disk without enough free space.
With exit code 45, `update --progress` adds `@@UPDATES <count> <size>`, as dnf gives them
(`@@UPDATES 212 1.4 GiB`), if dnf could work them out. `fedora-updates --progress` has the same `@@PROGRESS` lines.
`mok-cleanup --progress` only adds `@@LEFT <name>` lines, with exit code 49: what still needs the key.

`recovery` in `status --json` is there after an update was cut off or couldn't be undone:
`restored` (the previous driver is back), `incomplete` (`left[]` says what isn't), `unfinished`
(there's still an undo record, but no update or recovery is running: the recovery failed, never
ran or was cut off too) or `nouveau` (the NVIDIA driver couldn't be put back, and nouveau starts
instead). After the last three, `update` repairs it. The next successful update clears it.

`setup --password-stdin`, `mok-cleanup --password-stdin --yes`, `restore --password-stdin --yes` and `remove-key --password-stdin --yes` read the one-time
MOK password (8–256 characters) from stdin, hash it with `mokutil --generate-hash` (also
via stdin) into a private temp file, pass it with `--hash-file`, and wipe it. The
password never appears on a command line.

### Where the kernel comes from

The driver only loads on the exact kernel it was built for, and Fedora's repos
only keep the newest one. `update` looks for that exact version in this order:

1. the enabled repos;
2. Fedora's updates archive (what `fedora-repos-archive` points to). It keeps
   past updates but can be weeks behind;
3. Koji, Fedora's build system, from `data/signed/<key>/`. Koji's normal
   download paths hold unsigned packages and are never used.

These are single downloads; no repo is added. Each file must be signed with
Fedora's release key (from `fedora-gpg-keys`) and be exactly the package asked
for. The kernel RPMs inside Universal Blue's image aren't used: they carry no
Fedora signature.

A first install takes the driver's kernel even if a newer Fedora kernel is
installed. Both stay, and the driver's one becomes the default.

`update` downloads and checks everything, and has dnf resolve the whole
transaction, before it changes anything. The hold in `dnf.conf` is written only
after the new driver is in place: a failed first install leaves `dnf.conf` byte
for byte as it was, and a failed update keeps the existing hold.

Downloads from the archive and Koji are tried five times with longer and longer
pauses, carrying on where they stopped. Kernel packages stay in
`/var/cache/nv-guardian` (root only) until an install succeeds, and their
signature is checked again every time they're used.

dnf gets these packages and the ones from the image as files, and doesn't check
signatures on those ("skipped OpenPGP checks for N packages"). So right before
the install, `update` compares each file with the checksum taken when it was
verified, makes sure dnf's plan holds no other files, and logs every one.

### Only the driver

The install adds no recommended packages and never updates the rest of the
system along the way. If the driver needs newer versions of packages that are
already installed, `update` stops (exit 45) and asks for Fedora's updates first.
On a first install it finds that out before the big download.

`fedora-updates` installs them: a normal `dnf upgrade` of the whole system, so the hold still
applies. It downloads everything first. Once the install has begun, closing the app or the
terminal doesn't stop it.

### More time at the blue screen

`restart --mok-timeout N` (10 to 30) restarts the computer and has the blue screen wait N
seconds for a key instead of 10. It counts for one start: MokManager deletes the setting when it
reads it. If it can't be set, the computer isn't restarted.

### When an install fails

Any failure counts, also a package script that failed while dnf exits 0. A
failed **first install** is undone: the packages it added are removed, replaced
ones (RPM Fusion's driver) are put back if they can still be had, and `/boot`,
the boot entries with their kernel arguments, the default kernel, `grubenv`,
`/etc/default/grub`, `/etc/kernel/cmdline` and the modprobe folders are restored
from copies and compared. Exit 43 means all of it matches; exit 44 lists what
doesn't. If the run was cut off (power, kill), the next `update` does this
first. Files that something else changed since then keep that change and
only lose the driver's kernel arguments.

### When an update fails

An update of a working driver is undone the same way, and the old driver is put back.

**The safety copy.** `/var/lib/nv-guardian/safety-copy` holds the packages of the
installed driver (about 500 MB) and their checksums. It's saved from the verified image
after each install. Before an update it has to be complete, with every package intact and
identical to the installed one in rpm's database, down to each file's checksum. If it isn't,
the image that driver came from is downloaded again (Universal Blue keeps older ones) and has
to pass the same signature check. If there's no copy at all, `update` stops (exit 51);
`--without-copy` goes on anyway and says so in the system log. It's refused with `--auto`.

**The order.** Nothing changes before the downloads, the checks, a test run of the update and
a test run of the way back have passed, and there's enough disk space (exit 52 otherwise,
before the first download). Then:

1. The new kernel is added next to the old one, which stays the default.
2. The driver packages are swapped in one transaction.
3. The startup image is built to one side, checked, and only then put in place.
4. The new module is checked: signer, version and kernel.
5. The new kernel becomes the default, and the hold and record are written.

If any of it fails, the copy's checksums are checked again and the old driver goes back in one
rpm transaction, without the internet. A damaged file is replaced from the same image, downloaded again: the image
has to pass the signature check, and the file must have the recorded checksum. The result is compared with the state before.

**Power cuts.** `nv-guardian-recover.service` is turned on before the first change and off at
the end. After a cut it runs `nv-guardian-cli recover` at the next start, before the login screen.
Plymouth, if it's running, shows "NV Guardian is restoring your previous driver. Don't turn off
your computer." It tries once. If it fails or takes longer than 10 minutes, startup goes on, and `status`
says so. Without a cut-off update it does nothing.

**If the old driver can't be put back**, because the safety copy was damaged after the check and the
PC is offline (or that version can't be had any more), the copy isn't used, and the PC has no NVIDIA
driver until the next `update` (exit 44). So that Fedora still starts to a desktop, the settings that
keep nouveau off are then turned off: the lines in modprobe.d become comments with a mark, the
kernel arguments go, and the startup image is built again. The next `update` brings them back with the
driver. This never happens while a kernel in the boot menu has a complete driver: the modules, their
firmware and the libraries, all of one version. If only another kernel has one, that kernel becomes
the default. A module left without its libraries is removed first, so that it doesn't compete with
nouveau. At startup the recovery waits up to 30 seconds for the network, and the
download may take 5 minutes.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | error |
| 2 | usage error |
| 10 | update available (`check-update`) |
| 20 | done, restart required (`update`, `setup`, `mok-cleanup`, `kargs`, `restore`, `remove-key`, `fedora-updates`, `status`) |
| 30 | setup incomplete (`check`, `kargs`, `mok-cleanup --json`) |
| 40 | not available right now: no driver image for this Fedora version, or Fedora doesn't offer its exact kernel (`update`, `can-install`) or that kernel's `kernel-devel` (`restore`). Nothing was changed |
| 41 | a signature is missing, wrong or can't be checked (`update`, `check-update`). Nothing was changed |
| 42 | a download or the test run of the install failed (`update`, `restore`, `fedora-updates`). Nothing was changed |
| 43 | it failed part way and was undone; everything is as it was before (`update`) |
| 44 | it failed part way and something couldn't be put back; the output lists it (`update`), or says how it is now (`restore`) |
| 45 | Fedora's updates have to be installed first (`update`, `restore`). Nothing was changed |
| 46 | Fedora's download server had a problem, but the network works (`update`, `restore`). Nothing was changed |
| 47 | the other driver can't be installed on this computer (`restore`). Nothing was changed |
| 48 | `restore` failed, but the driver and the hold are still as they were |
| 49 | a key that would be removed is still needed by something installed, e.g. RPM Fusion's driver; the output lists it (`mok-cleanup`). Nothing was changed |
| 50 | another run is still in progress after waiting a minute (`check-update`) or 30 minutes (`update`, `fedora-updates`). Nothing was changed |
| 51 | there's no copy of the current driver to go back to (`update`; see `--without-copy`). Nothing was changed |
| 52 | not enough free disk space (`update`). Nothing was changed |

## Development

```bash
make lint   # shellcheck + bash -n
make test   # offline tests: no root, no network, no system changes
```

The tests never read the machine they run on, so they give the same result
on any PC and in mock. Every system path (`/sys`, `/proc`, `/etc/os-release`,
the settings file, …) points into a fake machine in a temp dir, `uname` is
fixed, and `PATH` holds only plain tools (`REAL_TOOLS` in `tests/run.sh`).
Any other command (mokutil, rpm, modprobe, systemctl, …) must be stubbed by
the test; one that isn't fails the run. The settings file is read when
`main()` starts, so tests can redirect it. Needs bash, coreutils, diffutils,
findutils, gawk, grep, sed, util-linux-core, jq, openssl and dnf5 (asked how
it reads a merged `dnf.conf`, with an empty install root).

## Caveats

- Kernel updates arrive when Universal Blue builds for them, usually within days of Fedora.
- This is a community workaround, not supported by Fedora, RPM Fusion, Universal Blue or Epic. The long-term fix is NVIDIA's in-kernel Nova driver, which Fedora will sign like any other module.
- Use it at your own risk. Keep `restore` in mind and read `--dry-run` output before the first switch.
- A first install may leave one extra kernel until the next driver update, which removes it. Until then, dnf may warn "Exceeded installonly_limit".

## Credits

The idea of using Universal Blue's signed modules on stock Fedora came from the community. AmilieFOSS and deandark ([FortniteOnLinux](https://deandark.me/FortniteOnLinux/)) published the first scripts. This is an independent implementation. Drivers and signing by [Universal Blue](https://universal-blue.org/); `nvidia-driver-selinux` from [negativo17](https://negativo17.org/). [nvidia-flatpak-sync](https://github.com/CrowOfTheNorth/nvidia-flatpak-sync): keeps Flatpak's NVIDIA runtimes in step with the driver (MIT).

## License

GPL-3.0-or-later; see [LICENSE](LICENSE). Copyright (C) 2026 CrowOfTheNorth.
The Flatpak sync is based on nvidia-flatpak-sync, which is MIT-licensed (compatible
with the GPL).
