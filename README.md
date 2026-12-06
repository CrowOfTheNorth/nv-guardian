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
signed-nvidia check                 # what's stopping EAC right now?
sudo signed-nvidia setup            # verify + queue the Universal Blue key, then reboot and enroll it
sudo signed-nvidia update --dry-run # preview: kernel, driver, packages; changes nothing
sudo signed-nvidia update           # switch / update; reboot when it says so
signed-nvidia check                 # remove your old akmods MOK if it's flagged, then reboot
```

Then keep it current, either by hand (`sudo signed-nvidia update` every week or so) or automatically:

```bash
sudo signed-nvidia timer on
signed-nvidia status
```

### Coming from deandark's `fortnite-on-linux`

`setup` detects it, disables its timer and moves its dnf override aside, so the two tools don't fight. Your enrolled Universal Blue key and installed driver are reused.

### Going back

```bash
sudo signed-nvidia restore   # RPM Fusion akmods driver, normal updates resume
```

## What it does differently

| | |
|---|---|
| **Checks before it trusts** | Pins the Universal Blue key by SHA-256, verifies the container image with cosign when available (`VERIFY_IMAGE=require` to enforce), and refuses any `nvidia.ko` not signed by Universal Blue, both before and after install. |
| **Only touches the kernel and driver** | Doesn't run a full-system `dnf upgrade` unattended. Everything else keeps updating through Discover / `dnf` as normal. |
| **Discover-safe hold** | Writes the hold into `/etc/dnf/dnf.conf`, which both dnf5 and PackageKit read, rather than a dnf5-only override file. `signed-nvidia doctor` shows whether Discover is really holding back kernels. |
| **Never leaves you without a driver** | New packages are installed in one transaction before RPM Fusion leftovers are removed; if anything fails, the GRUB default goes back to your previous kernel. |
| **Keeps EAC kernel args** | If `lockdown=integrity` etc. didn't carry over to the new kernel's boot entry, it adds them. |
| **Tells you when to reboot** | Desktop notification after an update, plus `status` shows a pending reboot or a driver/library mismatch. |
| **`check` command** | Full EAC v2 readiness report: Secure Boot, TPM, IOMMU, lockdown, BPF LSM, unsigned modules, out-of-tree module signers, and any MOK Epic won't accept. |
| **Dry run** | `--dry-run` resolves the real transaction without installing anything. |

## Configuration

Optional `/etc/signed-nvidia.conf`:

```bash
VERIFY_IMAGE=require   # warn (default) | require | off
NOTIFY=0               # no desktop notifications
```

## Caveats

- Kernel updates arrive when Universal Blue builds for them, usually within days of Fedora.
- This is a community workaround, not supported by Fedora, RPM Fusion, Universal Blue or Epic. The long-term fix is NVIDIA's in-kernel Nova driver, which Fedora will sign like any other module.
- Use it at your own risk. Keep `restore` in mind and read `--dry-run` output before the first switch.

## Credits

The idea of using Universal Blue's signed modules on stock Fedora came from the community. AmilieFOSS and deandark ([FortniteOnLinux](https://deandark.me/FortniteOnLinux/)) published the first scripts. This is an independent implementation. Drivers and signing by [Universal Blue](https://universal-blue.org/); `nvidia-driver-selinux` from [negativo17](https://negativo17.org/).

## License

MIT
