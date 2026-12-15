# Testing the RPM in a virtual machine

This walks through testing the `nv-guardian` RPM in a virt-manager VM: a fresh Fedora 45
KDE install with Secure Boot and TPM. It covers installing by double-click,
the whole setup including the driver install, and the guided uninstall. The VM has no
NVIDIA card, so it uses nv-guardian-cli's `TEST_NO_GPU=1` override. Nothing here
touches the host's driver, keys or boot settings.

**One run, from a fresh install.** Don't install over an older test build; use a new VM or its
"fresh" snapshot. In this order:

| | What | Starts from | Ends with |
|---|---|---|---|
| 1 | Sections 1 to 5: build, VM, install | nothing | snapshot "fresh" (section 3) |
| 2 | Section 6, steps 1 to 5: setup up to the blue screen | "fresh" + the RPM | snapshot "key" |
| 3 | Section 9: updates that fail or are cut off, the startup service under SELinux | "key" | a good update (9f) |
| 4 | Section 6, steps 6 to 8 and its checks | "key" | snapshot "driver" |
| | Section 6a: a fresh setup with a strict umask, Flatpak apps and old settings | "fresh" + the RPM | |
| 5 | Section 8: the switch to RPM Fusion's driver and back | "driver" | |
| 6 | Section 7: the uninstall to nouveau | "driver" | |

**For 1.1.0 only:** 9h, then 9g, then 9i, from the snapshot "older driver" (9a).
**For 1.1.1 only:** 9j.

Two results are still open from an earlier test. Please write them down even if they're fine:
**`flatpak_sync_pending` after the restart** (section 6, checks: `null`), and the line
**"checked: no module settings or startup images keep nouveau from loading"** in the uninstall's
details (section 7, step 4).

Write down anything that differs from what's described here; that's what the
test is for.

## 1. Build the RPM (host)

Once (root, so run it yourself):

```bash
sudo dnf install mock
sudo usermod -aG mock $USER      # then log out and back in
```

Then:

```bash
cd ~/nv-guardian
make rpm                          # from the last commit; shut VMs down first if memory is tight
ls dist/*.noarch.rpm
```

You should get one file, `nv-guardian-<version>-<release>.fc45.noarch.rpm`. Without mock, `make rpm-local` builds the same file with this
machine's rpmbuild.

## 2. Create the VM (host)

Needs (root, once): `sudo dnf install virt-manager swtpm swtpm-tools edk2-ovmf`.

1. Download the Fedora 45 KDE Plasma Desktop live ISO.
2. virt-manager → **Create a new virtual machine** → Local install media →
   pick the ISO. Give it 4 to 8 GB of memory, 2 to 4 CPUs and a 30 GB disk.
3. On the last page, tick **Customize configuration before install**, then
   **Finish**.
4. **Overview:** Chipset **Q35**. Firmware: the Secure Boot one,
   `UEFI x86_64: /usr/share/edk2/ovmf/OVMF_CODE.secboot.fd` (the name may
   differ slightly; it ends in `secboot`). Apply.
5. **Add Hardware → TPM:** Type *Emulated*, Model *CRB*, Version *2.0*. Finish.
6. **IOMMU:** setup's firmware check needs one. Turn on XML editing
   (Edit → Preferences → General → *Enable XML editing*). Then, in Overview →
   XML:
   - inside `<features>`, add `<ioapic driver="qemu"/>`;
   - inside `<devices>`, add:
     ```xml
     <iommu model="intel">
       <driver intremap="on"/>
     </iommu>
     ```

   Apply. This works on AMD hosts too; it's an emulated Intel IOMMU.
7. **Begin Installation** and install Fedora as usual: the "Install to Hard
   Drive" icon, then reboot into the installed system.

## 3. Check the VM is ready (in the VM's Konsole)

```bash
mokutil --sb-state                            # expect: SecureBoot enabled
cat /sys/class/tpm/tpm0/tpm_version_major     # expect: 2
ls /sys/class/iommu                           # expect: dmar0 (anything, not empty)
```

If Secure Boot shows disabled, the VM was created with non-Secure-Boot
firmware or without enrolled keys. Recreate it with the `secboot` firmware.

In virt-manager, take a snapshot now: **"fresh"**.

**Snapshots don't include the VM's UEFI keys or its TPM.** After going back to a snapshot, the
security keys are still the ones from before. A key can then be enrolled already in a "fresh" VM,
or be missing in "key". Back them up and restore them along with the snapshot. Then check with
`mokutil --list-enrolled` in the VM before you test.

Turn on the test override (root, in the VM):

```bash
echo 'TEST_NO_GPU=1' | sudo tee /etc/nv-guardian.conf
```

## 4. Copy the RPM into the VM

On the host:

```bash
sudo firewall-cmd --zone=libvirt --add-port=8000/tcp     # until the host's next reboot
/usr/bin/python3 -m http.server 8000 --directory ~/nv-guardian/dist
```

In the VM's browser, open `http://192.168.122.1:8000/` and download the
`.rpm` file to Downloads. Stop the server with Ctrl+C afterwards; the
firewall port closes when the host reboots (or now, with
`sudo firewall-cmd --zone=libvirt --remove-port=8000/tcp`).

## 5. Install by double-click

In Dolphin → Downloads, double-click `nv-guardian-…rpm`. Discover should open
it; click **Install** and type your password. That's the whole install.

What to note:
- Before installing, Discover shows "nv-guardian-0" and a generic icon. It
  takes both from the file itself, and the package can't change them.
- After installing, does **Launch** open NV Guardian (not the uninstall page)?
  Search Discover for "NV Guardian" (restart Discover first): it should show
  "NV Guardian" and "CrowOfTheNorth". The icon is generic there until Plasma 6.9 (a Discover bug).
- If Discover refuses the file, in Konsole:
  `sudo dnf install ~/Downloads/nv-guardian-*.rpm`

Check:

```bash
rpm -q nv-guardian
rpm -qi nv-guardian | grep -E 'Vendor|Packager'   # expect: CrowOfTheNorth
systemctl is-enabled nv-guardian-check.timer nv-guardian-flatpak.service
                                  # expect: disabled, disabled
nv-guardian-cli status --json | grep -o '"test_no_gpu":[a-z]*'    # expect: true
ls -Z /usr/bin/nv-guardian        # expect: bin_t (not xserver_exec_t)
```

Open NV Guardian once, then:

```bash
ps -eZ | grep nv-guardian         # expect: unconfined_t
```

The app menu should now have **NV Guardian** and **Uninstall NV Guardian**,
both with the NV Guardian icon.

The window is dark, and so are its title bar and frame. Settings → **Use my system colors**
changes all of it to Plasma's colors and back, without a restart.

## 6. Setup and the driver install

1. Open **NV Guardian** from the app menu. The sidebar shows a red
   **TEST MODE (no NVIDIA graphics card)** tag. If the window doesn't open on
   Setup, click **Setup**.
2. **System check** should show a green "Everything looks good", with "Memory protection
   (IOMMU) found. Setup turns it on with the startup settings", and stay until
   you click **Continue**. If you get firmware instructions instead, go back to
   step 3.
3. Follow the steps: the overview, then the **startup settings** for
   anti-cheat games (password prompt), then **Restart**.
4. After the restart, NV Guardian should open by itself (setup's restart
   button turns that on). Setup continues at the **security key** step. Choose
   a one-time password (write it down), and it queues the key. Setup must then
   move on to the blue-screen steps, not ask for the password again. The VM needs
   internet here, since it downloads the Universal Blue key. Then
   **Restart**.
5. **Blue screen** (in the VM window, within about 10 seconds): press a key →
   **Enroll MOK** → **Continue** → **Yes** → type the one-time password →
   **Reboot**. Compare it with the drawings of the blue screen that setup
   showed before the restart.
   To test **MOK Manager timeout**, set it to 30 before **Restart now**. The steps and the
   phone page must say 30, and the blue screen must count down from 30. At the next blue
   screen with the setting left at 10, it must be 10 again.
   Once Fedora has started again, shut it down and take the snapshot **"key"**.
6. After the restart, setup should move on to installing the driver. Click
   **Install**. On a Fedora that isn't up to date, it must stop within a minute
   and show "Install Fedora updates first", with the number of updates, their size, **Install
   updates** and **Later**. Click **Install updates**. While it installs, the bar must move from
   66% towards 100%.
   It must end with "Restart to finish the updates", not go back to the same page.
   Restart; NV Guardian opens by itself. Click **Install**. "Replacing the old
   driver" must show as skipped, and no notification may appear while the window
   shows the result. It downloads about 1 GB. Under **Show details** you should see
   "image signature verified with Universal Blue's key" and, for each kernel
   package, "Fedora's signature is good", then "All … package files were
   verified". There must be no "scriptlet failed". It should end with **Restart**.

   To try the undo, take a snapshot before this step and turn the VM off hard
   while it says "Installing the new kernel and driver". Start it, open NV
   Guardian and click **Install** again: it first undoes the cut-off install.
7. Restart. Setup must not ask for another restart: it shows "Setup works on
   this test computer". The driver can't start without an NVIDIA card, and test
   mode accepts that. Leave both boxes ticked and click **Continue**.
8. Home must say "Test computer without an NVIDIA card · The driver is installed
   but not running", not "Ready" or "Unknown NVIDIA GPU". "NV Guardian is in your
   system tray" must not appear while the window is open, only once you close it.

Check:

```bash
mokutil --list-enrolled | grep -i -A2 'universal\|ublue'   # the key is listed
cat /proc/cmdline                                          # the anti-cheat arguments are there
uname -r                                                   # the driver's kernel
systemctl is-enabled nv-guardian-check.timer             # expect: enabled
nv-guardian-cli status --json | grep -oE '"(reboot_required|driver_library_mismatch|flatpak_sync_pending)":[^,]*'
                                                           # expect: false, false, null
rpm -qa gpg-pubkey --qf '%{SUMMARY}\n' | grep -i negativo   # expect: nothing
ls /var/cache/libdnf5 | grep nv-guardian                     # expect: nothing
grep -c 'nv-guardian managed block' /etc/dnf/dnf.conf    # expect: 2 (the hold)
sudo dnf remove nv-guardian                                # expect: refused (protected)
```

Then, without typing a password since the last restart: right-click the tray
icon → **Check for updates**. It must check without a password prompt,
and the tray and the Driver update page say "Checking for updates…" meanwhile.
Anything that changes something, such as the daily-check box in Settings, must
still ask.

Note anything confusing in the wording, missing icons, or windows that open
in odd places.

### 6a. A fresh setup, as on real hardware (release 15)

The first setup on a real PC found bugs that the VM had hidden: that PC has a stricter
`UMASK`, Flatpak apps but no NVIDIA runtime, and settings from an earlier install. Start from
"fresh" + the RPM, and before opening NV Guardian:

```bash
sudo sed -i 's/^UMASK.*/UMASK 027/' /etc/login.defs       # then restart the VM; umask must say 0027
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install flathub com.github.Matoking.protontricks   # a small app that needs GL and GL32
mkdir -p ~/.config/nv-guardian
echo '{"setup_complete": true, "switched_here": true}' > ~/.config/nv-guardian/settings.json
```

Open NV Guardian, click **Setup** and go through section 6. Check on the way:

| | Where | Must happen |
|---|---|---|
| 1 | Startup settings → **Apply** | "Restart to finish the startup settings", not the same page again. **Later**, then **Setup**: still the restart |
| 2 | After **Install** | "Restart to start using the new driver", never "The NVIDIA driver didn't start" |
| 3 | Each restart | The window opens by itself. Do the first one from the Plasma menu instead of **Restart now**. Before it, `ls ~/.config/autostart/nv-guardian.desktop` finds the file |
| 4 | Step 11 under **Show details** | It installs GL and GL32, then says "in step with the NVIDIA driver (version)". `flatpak list --runtime \| grep nvidia` shows both, already before the restart |
| 9 | After the last page | In **Settings**, "Start NV Guardian when I sign in" and "Check for driver updates every day" are ticked. The file above is there, and `systemctl is-enabled nv-guardian-check.timer` says `enabled` |

With a Flatpak app, `flatpak_sync_pending` keeps the driver's version in this VM: the driver
can't start without a card, so the last step, removing older runtimes, never comes.

## 7. The guided uninstall

Before you start, add a boot argument of your own:
`sudo grubby --update-kernel=ALL --args=modprobe.blacklist=nova_core`. It must still be
there afterwards.

1. App menu → **Uninstall NV Guardian**.
2. Choose **nouveau** as the driver (section 8 tests RPM Fusion). It should already be selected and marked as recommended,
   because there's no NVIDIA card. The password fields stay hidden until you
   tick the key box. Tick **Also remove the Universal Blue security key**, so the
   blue-screen Delete step gets tested too.
3. Enter a one-time password (for removing the key) and continue. The summary
   lists the NVIDIA driver only if you installed it in step 6. Below it, after a
   moment and without a password prompt, it must say "No other programs will be
   removed along with the driver", or list them if you installed some (CUDA tools,
   for example). Then start.
4. Watch the checklist: switch to nouveau → remove key → remove what NV
   Guardian added (including the startup settings) → your files → remove the
   program. Steps get ticked off as they finish. Each step should show real "removed: …" / "changed: …" lines.
   The details must say "checked: no module settings or startup images keep
   nouveau from loading", and only nv-guardian and the NVIDIA driver's packages
   may be removed, never Qt or PySide6 (`rpm -q python3-pyside6` still finds it).
   If a step fails, the page must say so and offer **Try again**. Please send
   the text under Details and `/var/log/dnf5.log` if that happens.
5. **Restart to finish.** Blue screen: press a key → **Delete MOK** →
   **Continue** → **Yes** → the password → **Reboot**.

Check for leftovers:

```bash
rpm -qa | grep nv-guardian                         # expect: nothing
grep -n exclude /etc/dnf/dnf.conf                  # expect: no kernel/nvidia hold
systemctl list-timers --all | grep nv-guardian     # expect: nothing
ls /etc/dnf/protected.d/                           # expect: no nv-guardian.conf
ls -d /var/lib/nv-guardian /etc/pki/nv-guardian 2>&1   # expect: No such file, twice
mokutil --list-enrolled | grep -i 'universal\|ublue'   # expect: nothing
cat /proc/cmdline                                  # anti-cheat arguments gone, your own still there
ls ~/.config/autostart ~/.config/nv-guardian 2>&1
```

`/etc/nv-guardian.conf` stays, because you created it yourself. Remove it
with `sudo rm /etc/nv-guardian.conf`.

## 8. Going back to RPM Fusion's driver

Start from the end of section 6 (driver installed and restarted, setup finished). A
snapshot there, "driver", lets you do sections 7 and 8 and each part below from
the same state. Give the VM **8 GB of memory** for this: the driver is built in `/tmp`,
which is memory. It downloads about 800 MB and needs about 4 GB of free disk space.

The VM has no NVIDIA card, so RPM Fusion's driver can't start either. What this tests is
the switch, the key on the blue screen and that Fedora still starts.

### 8a. RPM Fusion turned off

1. `dnf repolist --enabled | grep rpmfusion` must show no `rpmfusion-nonfree` or
   `rpmfusion-nonfree-updates`. If `rpmfusion-nonfree-nvidia-driver` is there (Fedora's
   "third-party repositories"), it has the driver too, so skip to 8b.
2. NV Guardian → **Settings**: **Restore RPM Fusion driver…** must be greyed out, with a note that its
   non-free software source is turned off and a link that opens in the browser.
3. **Uninstall NV Guardian…** must grey out RPM Fusion's driver with the same note. Click **Cancel**.

### 8b. Turn RPM Fusion on (root, in the VM)

```bash
sudo dnf install \
  https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm \
  https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$(rpm -E %fedora).noarch.rpm
dnf repolist --enabled | grep rpmfusion-nonfree      # expect: at least rpmfusion-nonfree
```

Take a snapshot ("RPM Fusion on"), and save the state to compare with:

```bash
rpm -qa | grep -v gpg-pubkey | sort > ~/before.txt; cp /etc/dnf/dnf.conf ~/dnf.before
```

### 8c. A conflict must stop it

This makes a small package that owns one of the driver's files:

```bash
sudo dnf install rpm-build
V=$(dnf -q repoquery --setopt=disable_excludes='*' --latest-limit=1 --qf '%{version}' akmod-nvidia); echo $V
F=/usr/share/nvidia-kmod-$V/nvidia-kmod-$V-x86_64.tar.xz
printf "Name: planted\nVersion: 1\nRelease: 1\nSummary: x\nLicense: MIT\nBuildArch: noarch\n%%description\nx\n%%install\nmkdir -p %%{buildroot}$(dirname $F); echo x > %%{buildroot}$F\n%%files\n$F\n" > planted.spec
rpmbuild -bb planted.spec && sudo rpm -i --nosignature ~/rpmbuild/RPMS/noarch/planted-1-1.noarch.rpm
rpm -qa | grep -v gpg-pubkey | sort > ~/before.txt
```

Restore from Settings again. Within a few minutes (it downloads the driver first) it must
say that RPM Fusion's driver can't be installed right now, that nothing was changed, and
"This is in the way: planted". Check, then remove the package:

```bash
rpm -qa | grep -v gpg-pubkey | sort | diff ~/before.txt - && echo same   # expect: same
cmp /etc/dnf/dnf.conf ~/dnf.before && echo same                          # expect: same (the hold)
sudo rpm -e planted
```

### 8d. The switch

1. Restore from Settings. The page shows each step: checking, **building the driver** (the
   long one: 1 to 10 minutes, depending on the CPUs), preparing the approval, switching,
   checking. Under **Show details** look for "built: NVIDIA … signed by this computer's own
   key", "Queuing the akmods key", "checked: RPM Fusion's driver … is ready", and only
   after those "Releasing kernel and NVIDIA packages". There must be no "scriptlet failed".
2. It ends with **Restart now** and the blue-screen steps. Before restarting:

   ```bash
   rpm -qa | grep -i nvidia | sort     # expect: akmod-nvidia, kmod-nvidia-<kernel>, xorg-x11-drv-nvidia…; no nvidia-driver…
   modinfo -k $(uname -r) -F signer nvidia            # expect: this computer's own key, not ublue
   sudo mokutil --list-new | grep Subject             # expect: that key
   grep -c 'nv-guardian managed block' /etc/dnf/dnf.conf      # expect: 0
   ls /etc/dnf/protected.d/                           # expect: no nv-guardian.conf
   sudo grubby --info=DEFAULT | grep args             # expect: rd.driver.blacklist=nouveau,nova_core
   ```
3. **Restart. Blue screen:** this is RPM Fusion's own key, made on this computer, so it isn't
   called Universal Blue. Press a key within about 10 seconds → **Enroll MOK** → (**View key
   0** shows a name made from the computer's name and a number) → **Continue** → **Yes** →
   the one-time password → **Reboot**.
4. Fedora must start to the desktop. Startup shouldn't stop to build the driver again (that
   would be "akmods" in `journalctl -b -u akmods`, building). Then:

   ```bash
   mokutil --list-enrolled | grep Subject     # expect: Fedora, Universal Blue and the new key
   sudo modprobe nvidia; echo $?; sudo dmesg | tail -5
   ```

   Without a card, "No such device" or "No NVIDIA GPU found" is right. "Key was rejected by
   service" means the key wasn't enrolled.

If the blue screen was missed, RPM Fusion's driver won't be allowed to start. Queue its key
again with `sudo mokutil --import /etc/pki/akmods/certs/public_key.der` and restart.

### 8e. A build that fails

Go back to "RPM Fusion on". Put a broken compiler in front of the real one, restore from
Settings, and remove it again:

```bash
printf '#!/bin/bash\nexit 1\n' | sudo tee /usr/local/bin/gcc; sudo chmod 755 /usr/local/bin/gcc
rpm -qa | grep -v gpg-pubkey | sort > ~/before.txt
# … restore from Settings …
sudo rm /usr/local/bin/gcc
```

It must say "The switch didn't work… Your driver wasn't changed and works as before". The two
`same` checks from 8c must pass, and `sudo mokutil --list-new` must show no key.

### 8f. From the uninstall, and back to the signed driver

- From "RPM Fusion on": **Uninstall NV Guardian** → **The RPM Fusion NVIDIA driver**. The
  first step must behave exactly like 8d; then the rest is removed as in section 7.
- From the end of 8d: open **Setup** and install the signed driver again. Its kernel is the
  one RPM Fusion's module was built for, which used to fail. It must work, and
  `rpm -qa | grep -E 'akmod-nvidia|xorg-x11-drv-nvidia'` must be empty afterwards.

## 9. Driver updates that fail

The VM has to start with last week's driver. This makes the download tool ask for the image of
kernel 7.3.4 (NVIDIA 620.73.04) instead of the newest one. It's also signed by Universal Blue,
and the signature is still checked.

### 9a. Install the older driver

Start from the snapshot "key": the security key is enrolled, but the driver isn't installed yet
(section 6, after the blue screen).

```bash
sudo mv /usr/bin/skopeo /usr/bin/skopeo.real
sudo tee /usr/bin/skopeo >/dev/null <<'EOF'
#!/bin/bash
exec /usr/bin/skopeo.real "${@/%:main-45/:main-45-7.3.4-300.fc45}"
EOF
sudo chmod 755 /usr/bin/skopeo
```

Install the driver from Setup, restart, finish setup. Then put the real tool back, and save the state:

```bash
sudo mv /usr/bin/skopeo.real /usr/bin/skopeo
rpm -q kmod-nvidia; uname -r                            # expect: 620.73.04 and 7.3.4
sudo ls /var/lib/nv-guardian/safety-copy/rpms | wc -l # expect: about 18
systemctl is-enabled nv-guardian-recover.service      # expect: disabled
cat > ~/state.sh <<'EOF'
rpm -qa | grep -v gpg-pubkey | sort
sudo find /boot -type f ! -name grubenv ! -path '/boot/efi/*' -exec sha256sum {} + | sort -k2
sudo sha256sum /etc/dnf/dnf.conf /var/lib/nv-guardian/state
rpm -V $(rpm -qa 'kmod-nvidia*' 'nvidia-driver*' 'nvidia-kmod*') | grep -E '^(..5|missing)'
sudo grubby --default-kernel
EOF
bash ~/state.sh > ~/before.txt
```

Take a snapshot, "older driver". Every part below starts from it. **Check for updates** must
offer the newer driver.

**Each time you go back to the snapshot**, run this, so that the boot menu shows and is easy to catch
in 9e:

```bash
sudo grub2-editenv - unset menu_auto_hide
```

**A newer NV Guardian on an older snapshot:** quit NV Guardian from its tray icon, install the new
RPM over the old one, start NV Guardian again and save the state again (it lists all packages,
NV Guardian too):

```bash
sudo dnf install ./nv-guardian-*.noarch.rpm
rpm -q nv-guardian kmod-nvidia                  # expect: the new release, and still 620.73.04
systemctl is-enabled nv-guardian-recover.service    # expect: disabled
bash ~/state.sh > ~/before.txt
```

### 9b. The startup image fails

```bash
sudo mv /usr/bin/dracut /usr/bin/dracut.real
sudo tee /usr/bin/dracut >/dev/null <<'EOF'
#!/bin/bash
[[ "$*" == *"/var/tmp/nv-guardian"* ]] && { echo "forced failure" >&2; exit 1; }
exec /usr/bin/dracut.real "$@"
EOF
sudo chmod 755 /usr/bin/dracut
```

Update from the app. It must fail at "Preparing the system to start with the new driver", then
say that everything was put back. Then:

```bash
sudo mv /usr/bin/dracut.real /usr/bin/dracut
bash ~/state.sh | diff ~/before.txt - && echo same      # expect: same
```

Restart. Fedora must start with 7.3.4 as before. Universal Blue builds the driver, so no build
happens on the PC; this is the step where a "build" can fail.

### 9c. Power cut

Update from the app. While it says "Preparing the system to start with the new driver", use
virt-manager's **Force Off**. Start the VM again:

- Startup takes a little longer (about 20 seconds more in a container), then the login screen appears.
  Until then the startup screen says "NV Guardian is restoring your previous driver. Don't turn
  off your computer."
- A notification says so too, with a **View update** button. Home says that the update was interrupted and the previous driver is back. **OK** hides it.
- Nothing asks for another restart if 7.3.4 is already running.

```bash
journalctl -b -u nv-guardian-recover.service          # expect: "Undone. …", no "scriptlet failed"
systemctl is-enabled nv-guardian-recover.service      # expect: disabled
bash ~/state.sh | diff ~/before.txt - && echo same      # expect: same
sudo ausearch -m avc -ts boot | grep -E 'nv-guardian-cli|rpm|dracut'    # expect: nothing
```

If the new kernel was the one that started, it stays installed (only its lines differ), and one
more restart goes back to 7.3.4. Try it once more with **Force Off** during "Replacing the old driver".

### 9d. The recovery service can't block startup

Make the recovery itself fail: cut the power as in 9c, but before that run

```bash
sudo mkdir -p /etc/systemd/system/nv-guardian-recover.service.d
printf '[Service]\nExecStart=\nExecStart=/bin/false\n' | sudo tee /etc/systemd/system/nv-guardian-recover.service.d/test.conf
```

The login screen must still appear, the notification must have a **Repair now** button, and Home one
button, **Repair and update to …**. **Repair now** asks for the password and starts the repair; a click on the notification itself
only opens the Driver update page.

```bash
nv-guardian-cli status --json | grep -oE '"(result|kernel_mismatch)":[^,}]*'    # expect: true and "unfinished"
```

Then remove that folder, run `sudo systemctl daemon-reload`
and restart: now the recovery must work, as in 9c.

Once more from the snapshot, this time with the repair from the app instead of that last restart.
The title must be "Repairing the interrupted update", and the step count must match the list.

### 9e. A damaged copy

From the snapshot, cut the power during "Replacing the old driver". Before starting Fedora again,
damage the copy: in the boot menu press `e`, add `systemd.mask=nv-guardian-recover.service` to
the `linux` line, press Ctrl+X, log in and run

```bash
f=$(sudo sh -c 'ls /var/lib/nv-guardian/safety-copy/rpms/kmod-nvidia*.rpm'); echo x | sudo tee -a "$f" >/dev/null
```

- **Online:** restart. The driver must come back, and the journal must show the download and
  "image signature verified". Startup waits up to 30 seconds for the network.
- **Offline** (from the snapshot again, the VM's network unplugged before the restart): startup
  goes on. The NVIDIA driver can't be put back, so Fedora's basic driver (nouveau) must not be kept
  off any more:

  ```bash
  grep -rE '^[^#]*nouveau' /etc/modprobe.d /usr/lib/modprobe.d    # expect: nothing
  sudo grubby --info=ALL | grep nouveau                           # expect: nothing
  sudo lsinitrd | grep -E '/nvidia[^/]*\.ko'                      # expect: nothing
  rpm -q kmod-nvidia                                              # expect: not installed
  nv-guardian-cli status --json | grep -o '"result":[^,}]*'       # expect: "nouveau"
  journalctl -b -u nv-guardian-recover.service                    # expect: what's missing, no "Restart once more"
  ```

  The module must go even if the cut left it in place (at about 28 of 38): without its libraries
  it's of no use, and it would compete with nouveau.

  Restart once more, still offline: Fedora must reach the desktop. Home, the tray and a notification
  say that the computer uses Fedora's basic graphics driver and needs an internet connection for the repair.
  Then plug the network in and click the repair button on Home. It must finish, and after a restart
  the first command shows `blacklist nouveau` again. The VM has no NVIDIA card, so this shows that
  Fedora starts and that the settings go and come back, not nouveau running a real card.

In 9b to 9d the old driver comes back, so this must not happen there: the first command must still
show `blacklist nouveau`.

### 9f. No way back, and a good update

```bash
sudo mv /var/lib/nv-guardian/safety-copy /root/
sudo mv /usr/bin/skopeo /usr/bin/skopeo.real
printf '#!/bin/bash\n[[ "$*" == *inspect* && ( "$*" == *main-45-7* || "$*" == *@sha256* ) ]] && { echo "manifest unknown" >&2; exit 1; }\nexec /usr/bin/skopeo.real "$@"\n' | sudo tee /usr/bin/skopeo >/dev/null
sudo chmod 755 /usr/bin/skopeo
```

Update from the app: it must ask "Update without a way back?", with **Not now** as the
default button (press Enter: nothing happens to the driver). Then put both back:

```bash
sudo mv /usr/bin/skopeo.real /usr/bin/skopeo; sudo mv /root/safety-copy /var/lib/nv-guardian/
```

Update once more, without any of the tricks. It must finish, and after a restart `uname -r` and
`rpm -q kmod-nvidia` show the new versions.

### 9g. NV Guardian is closed or killed during an update

Each part starts from the snapshot "older driver", with the new RPM installed over the old one as
described in 9a, or from the snapshot "upgraded" (9h), which already has both. First check what the new package did to the Flatpak service:

```bash
rpm -q nv-guardian                                      # expect: 1.1.0 or newer
systemctl is-enabled nv-guardian-flatpak.service        # expect: disabled
```

This shows how an update ended, as the app sees it:

```bash
cat > ~/run.sh <<'EOF'
nv-guardian-cli status --json | grep -oE '"last_run":(null|\{[^}]*\})'
tail -n 3 /var/lib/nv-guardian/update.log
EOF
```

**1. Closing the window without a tray.** Quit NV Guardian from its tray icon. Open Konsole, then
take the panel and its tray away:

```bash
systemctl --user stop plasma-plasmashell.service
```

Press Alt+Space, type "NV Guardian" and press Enter. The window opens. **Wait three minutes**, until
it has stopped looking for a tray, then start the update. During "Replacing the old driver", close the window:

- It stays open and says "Please wait: a driver operation is still running." **OK** closes only
  that message, and the progress goes on behind it.
- The update finishes and asks for a restart. Now the window closes, and NV Guardian ends:
  `pgrep -x nv-guardian` shows nothing.

```bash
bash ~/run.sh                  # expect: "result":"installed", and "Done. Restart to use kernel …"
systemctl is-enabled nv-guardian-flatpak.service    # expect: enabled (work for after the restart)
systemctl --user start plasma-plasmashell.service
```

Open NV Guardian again: it must **not** say how the update ended, because you saw it. Restart the VM:

```bash
uname -r; rpm -q kmod-nvidia                        # expect: the new versions
systemctl is-enabled nv-guardian-flatpak.service    # expect: disabled (give it a minute)
```

**2. The tray comes late.** This can be done in the same VM. Quit NV Guardian, stop the panel as
above, start NV Guardian with Alt+Space and close its window. Within two minutes run
`systemctl --user start plasma-plasmashell.service`. The tray icon must appear, and open the window.

**3. Killed while it installs.** From the snapshot. Start the update from the app. During "Replacing
the old driver":

```bash
pkill -KILL -x nv-guardian; sleep 1; bash ~/run.sh    # expect: "result":"running"
```

Open NV Guardian again right away. Home and a notification say that the update is still running and not to turn off
the computer. Leave it open. A few minutes later they say that the update finished while NV Guardian was
closed, which driver is installed, and to restart. Don't click **OK** yet:

```bash
bash ~/run.sh                  # expect: "result":"installed", and "Done. Restart to use kernel …"
systemctl is-enabled nv-guardian-recover.service        # expect: disabled
sudo ls /var/lib/nv-guardian/undo                       # expect: No such file or directory
sudo ausearch -m avc -ts boot | grep -E 'nv-guardian-cli|rpm|dracut|tee'    # expect: nothing
```

In Settings, **Copy diagnostics** must contain "Last driver update (/var/lib/nv-guardian/update.log)".
Restart. `uname -r` and `rpm -q kmod-nvidia` show the new versions. NV Guardian still says that the
update finished, now without asking for a restart. **OK** hides it, also after quitting and opening NV Guardian again.

**4. Killed, opened only after the end.** From the snapshot, as in 3, but kill it during "Preparing the
system to start with the new driver", and open NV Guardian once `bash ~/run.sh` says `installed`. The
message must be there at once.

**5. Killed during the download.** From the snapshot. Kill it during "Downloading the new driver".
Wait until `bash ~/run.sh` says `unchanged` (it stops at its next output, which can take until the
download is done; there's no log file in this case). Open NV Guardian: the update "stopped before
anything was changed", and the notification offers **View update**.

```bash
bash ~/state.sh | diff ~/before.txt - && echo same      # expect: same
```

**6. Killed, and then the update fails.** From the snapshot. Make the startup image fail as in 9b, start
the update, and kill NV Guardian during "Replacing the old driver". When `bash ~/run.sh` says `undone`, put
`dracut` back and open NV Guardian: the update "didn't work, so NV Guardian put everything back the way
it was". The state must be the same as before (the command in 5).

**7. Killed without a way back.** From the snapshot. Do 9f up to the question, choose to update anyway,
and kill NV Guardian during "Replacing the old driver". The update must finish as in 3. This is the case that
1.0.0 could leave half done. Afterwards put `skopeo` back as in 9f, but not the old copy:
the update saved a new one.

### 9h. The upgrade from 1.0.0

Start from the snapshot "older driver". You need both RPMs, 1.0.0 and the new one, in the VM's
Downloads folder. Quit NV Guardian from its tray icon, then:

```bash
sudo grub2-editenv - unset menu_auto_hide
sudo dnf install ~/Downloads/nv-guardian-1.0.0-1.fc45.noarch.rpm
rpm -q nv-guardian                                  # expect: 1.0.0-1
```

1. Open NV Guardian. In **Settings**, set **"Remind me later" default** to **1 week** and tick **Use my
   system colors**. Leave the popups and the start at sign-in as they are; 9g needs them.
2. Close the window and take a screenshot of the tray icon. Quit NV Guardian from the tray, then:

```bash
cp ~/.config/nv-guardian/settings.json ~/settings-1.0.0.json
ls ~/.config/autostart/ > ~/autostart-1.0.0.txt
systemctl is-enabled nv-guardian-check.timer        # write it down
sudo dnf upgrade ~/Downloads/nv-guardian-1.1.0-1.fc45.noarch.rpm
rpm -q nv-guardian kmod-nvidia                      # expect: 1.1.0-1, and still 620.73.04
systemctl is-enabled nv-guardian-check.timer        # expect: as before
systemctl is-enabled nv-guardian-recover.service nv-guardian-flatpak.service    # expect: disabled, twice
```

3. Open NV Guardian. The settings from step 1 must be as you left them, and the window must have Plasma's
   colors. **GPU temperature** in Settings says "Not available right now: it needs the NVIDIA driver to
   be running", because the VM has no card.
4. Close the window. The tray icon must look as in the screenshot: the same shield, the same dot in the
   lower right if there was one, no number. Its menu has no "Show GPU temperature".
5. Quit NV Guardian from the tray and compare the files:

```bash
cat > ~/compare.py <<'EOF'
import json, pathlib
home = pathlib.Path.home()
old = json.loads((home / "settings-1.0.0.json").read_text())
new = json.loads((home / ".config/nv-guardian/settings.json").read_text())
print("changed:", {k: (v, new.get(k)) for k, v in old.items() if k != "window_geometry" and new.get(k) != v})
print("temperature on:", new.get("temp_enabled", False))
EOF
python3 ~/compare.py                                # expect: changed: {}, temperature on: False
ls ~/.config/autostart/ | diff ~/autostart-1.0.0.txt - && echo same    # expect: same
```

**With a pretend card.** "Not available" alone doesn't show that the feature is off. This starts NV Guardian
so that it sees a card at 45°C. It changes nothing in the system, and it's over when NV Guardian quits.
Use it only for the GPU temperature: started like this, NV Guardian can't do anything that needs your password.

```bash
cat > ~/pretend-card.sh <<'EOF'
#!/bin/bash
d=~/pretend-card; mkdir -p $d; echo 620.85.02 > $d/version
printf '#!/bin/bash\n[[ "$*" == *tlimit* ]] && echo "0, GPU-test, 00000000:01:00.0, 45, 30, 5, 43, Pretend card"\n' > $d/nvidia-smi
chmod 755 $d/nvidia-smi
exec bwrap --dev-bind / / --tmpfs /sys/module --ro-bind $d/version /sys/module/nvidia/version \
     --setenv PATH "$d:$PATH" nv-guardian --show
EOF
bash ~/pretend-card.sh
```

6. **GPU temperature** in Settings now has a button, with "Off" next to it. The tray icon still has no number. Its
   menu has "Show GPU temperature", not ticked. On the page, "Show the temperature on the tray icon" and "Play a
   sound when too hot" aren't ticked. Don't turn anything on. Quit NV Guardian from the tray.

For 9g, save the state with the new package, shut the VM down and take the snapshot **"upgraded"**:

```bash
bash ~/state.sh > ~/before.txt
```

### 9i. The uninstall removes the temperature settings and sounds

Start from the snapshot "upgraded" (9h). Quit NV Guardian from the tray, then:

```bash
cp /usr/share/sounds/ocean/stereo/battery-caution.oga ~/my-sound.oga
bash ~/pretend-card.sh
```

1. **Settings → GPU temperature…**: tick **Show the temperature on the tray icon**. The icon shows 45.
2. Tick **Play a sound when too hot**. Under **Sound** choose **Custom…** and pick `my-sound.oga` from your home
   folder. It plays, and the list shows its name.
3. Set **Volume** to about 50%, and **Yellow from** under **Advanced** to 70°C. Quit NV Guardian from the tray.

```bash
grep -E '"temp_(enabled|sound|yellow|volume)"' ~/.config/nv-guardian/settings.json
                                        # expect: true, "own:my-sound.oga", 70, about 50
ls ~/.config/nv-guardian/sounds         # expect: my-sound.oga
ls ~/.local/state | grep 'NV Guardian'  # expect: NV Guardianstaterc (KDE's file dialog made it)
```

4. App menu → **Uninstall NV Guardian**, not the script. Choose **nouveau** and leave **Also remove the Universal
   Blue security key** unticked; section 7 tests that. **Continue**, then **Uninstall**.
5. Every step must be ticked off. **Show everything that was removed** must list `settings.json`,
   `sounds/my-sound.oga`, `sounds/` and `NV Guardianstaterc`. Click **Restart to finish**. After the restart:

```bash
rpm -q nv-guardian                      # expect: not installed
ls -d ~/.config/nv-guardian ~/.local/state/nv-guardian ~/.cache/nv-guardian    # expect: No such file, three times
find ~ \( -iname '*nv-guardian*' -o -iname '*nv guardian*' \) -not -path "$HOME/Downloads/*"    # expect: nothing
ls ~/my-sound.oga                       # expect: still there; only NV Guardian's copy goes
```

What's left is from this test: `~/pretend-card*`, `~/my-sound.oga`, `~/settings-1.0.0.json`, `~/autostart-1.0.0.txt`,
`~/compare.py`, the RPMs in Downloads and `/etc/nv-guardian.conf`. Plasma keeps its own list of tray icons, and Qt and KDE keep
file dialog settings that all programs share (`QtProject.conf`, `kdeglobals`); those aren't NV Guardian's.

### 9j. A new kernel with the same driver version

Start from a snapshot whose driver has the same version as Universal Blue's newest, but for an older kernel (for
example 620.85.02 for 7.3.7, when 7.3.8 is out). Install the new RPM, then **Update now** in NV Guardian. Every step
must be ticked off. Restart, then:

```bash
uname -r                                # expect: the new kernel
rpm -q kmod-nvidia                      # expect: the same version as before the update
rpm -ql kmod-nvidia | grep nvidia.ko    # expect: one file, in the new kernel's folder
modinfo -F signer nvidia                # expect: ublue kernel
sudo modprobe nvidia                    # without a card: "No such device", never "Key was rejected by service"
```

## Not covered here

- Updates with a real card, Flatpak runtime sync and anything needing a working NVIDIA driver.
- Signed packages, the repository and self-update (part 2b).
