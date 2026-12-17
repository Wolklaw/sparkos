# Your Windows in a Spark Boxes machine

You can run the Windows that is already on your PC in a Spark Boxes machine, with its programs, files and activation, instead of installing a new one. This page says what Spark Boxes does, what it checks, and what it can't promise. The command line does it for now (Spark Boxes 0.2.0); the window shows and runs the machine once it exists.

## Two ways in

**Windows on its own drive of this PC: use it where it is.** Nothing is copied and no space is needed. The same Windows then starts either on the PC itself (pick it at boot) or in the machine, never both at once.

```bash
spark-boxes --drives                       # which drives a machine may use
spark-boxes --import /dev/nvme0n1          # the drive Windows is on: a machine called Windows
spark-boxes Windows                        # start it and open its screen
```

**A disk image: copy it.** Make one from inside Windows with Microsoft's Disk2vhd (VHDX), or bring one from VirtualBox, VMware or Hyper-V (VDI, VMDK, VHD, VHDX), or a raw image. Spark Boxes converts it to qcow2 in libvirt's storage (`/var/lib/libvirt/images`), which asks for your password once; the original is only read. It needs about as much free space as the image holds (a compressed VMDK: its whole size), plus 10 GB left over, since that storage is on the system drive.

```bash
spark-boxes --import ~/Old-PC.vhdx --system win10
```

Options: `--name`, `--system win11|win10|linux|other` (default win11), `--cpus`, `--memory MB`, `--disk-bus nvme|sata|virtio`, `--this-pc` / `--no-this-pc`.

## What Spark Boxes checks

- **Never the system disk or a read-only drive.** A drive holding the running SparkOS (found by its mounts, through btrfs subvolumes, multi-drive btrfs, LUKS, LVM and RAID) is refused. So is a Windows drive whose letter is set to `ro` in `/etc/sparkos/windows-drives.conf` (none is by default), recognised by its partition even when it is off, locked or unmounted. So is a single partition: Windows boots from the whole drive, and a drive with no fixed name in `/dev/disk/by-id` (its `/dev` name can change at the next boot).
- **Nothing here may use the drive while the machine runs.** Two systems writing one NTFS volume destroys it, and even a read-only mount here reads stale data while Windows writes. A part held open without a mount (an unlocked encrypted volume, LVM, RAID) counts too. The machine can be made while the drive is mounted, but it won't start until it isn't. SparkOS opens your Windows drives at every start, so the message tells you to turn that drive's letter off:

  ```
  # /etc/sparkos/windows-drives.conf
  C off
  ```
  then `sudo systemctl restart sparkos-windows-drives`. Spark Boxes checks when the machine starts (from Spark Boxes, not from `virsh`), not while it runs: don't mount that drive (Spark Disks, Spark Files) while the machine is on.
- **No snapshots** for a machine on a real drive: a snapshot would move its changes into a file that the PC's own Windows never sees. Deleting the machine never deletes or wipes the drive.
- **Images that pull in other files are refused** (a backing file, a qcow2 data file, a VMDK split over several files), checked as you before the root copy runs.
- **One drive, one machine.**

## The machine it makes

- It boots the existing disk first, with UEFI, so Windows' own boot manager starts unchanged. `--system win11` adds Secure Boot (Microsoft keys) and a TPM 2.0, as for a new Windows 11 machine.
- **The disk stays on the kind of controller Windows booted from.** A drive that is NVMe gets an emulated NVMe controller with the drive's real serial number, so Windows finds the storage driver it already starts with. Other drives and images go on SATA. If Windows stops with INACCESSIBLE_BOOT_DEVICE, import again with the other `--disk-bus`.
- Network (e1000e) and screen (VGA) need no driver. GET WINDOWS DRIVERS in the window adds the faster virtio drivers later, as for any Windows machine.
- **This PC's identity** (`--this-pc`, on by default for a Windows drive of this PC): the machine copies the motherboard's SMBIOS strings (system, board, chassis, and BIOS when libvirt reports it) and the system UUID, read through libvirt. Windows ties a digital licence to this hardware, so the machine looks like the PC it was activated on. Only one machine can carry this identity. It is off by default for an image, which may come from another PC.

## What it can't promise

- **Activation.** The rest of the hardware still differs (graphics, network card, TPM), so Windows may say it isn't activated. With a digital licence linked to your Microsoft account: Settings, System, Activation, Troubleshoot, "I changed hardware on this device recently". A product key held in the PC's firmware (OEM, the ACPI MSDM table) isn't passed to the machine; Spark Boxes says when the PC has one, and you can type that key in Settings, Activation.
- **The licence.** Microsoft's licence terms allow one installed copy per licence, on a physical or a virtual device. Using the Windows on your drive in place is still that one copy. A copied image is a second copy while the original Windows stays installed. Spark Boxes doesn't decide this for you; read your licence terms.
- **BitLocker** and **Windows Hello** keys live in the PC's TPM, which the machine doesn't have. With BitLocker on, have the recovery key ready (account.microsoft.com/devices/recoverykey); Hello's PIN doesn't work in the machine: sign in with your password.
- **Hibernation.** If Windows was hibernated or shut down with Fast Startup, it may try to resume on hardware it doesn't know. Keep Fast Startup off and shut Windows down fully before starting it the other way.
- **Games and graphics.** The machine has a basic virtual screen, no GPU of its own: fine for programs and files, not for games.
- **Windows installed the old way (BIOS, MBR disk)** doesn't start: the machine is UEFI only.
- **Windows on the same drive as SparkOS** can't be used in place (whole drives only). Use Disk2vhd and import the image.

## Tested

The tests (`files/spark-boxes/tests/test_import.py`) cover the identity filtering, the drive checks on a made-up sysfs, image checks with the real qemu-img, and the import, start, snapshot and delete guards on libvirt's test driver. libvirt 12.6 turns the machine into the intended QEMU setup (this PC's UUID and SMBIOS, the NVMe controller with the drive's serial, the drive opened directly, booting first). A real Windows has not been started this way yet.
