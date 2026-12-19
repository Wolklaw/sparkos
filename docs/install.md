# Installing SparkOS

There are two ways to install it:

- **A drive of its own.** SparkOS takes a whole drive and erases it. This is the way to go when
  SparkOS is going to be your only system, or when Windows is on another drive.
- **Next to Windows, while you move over.** SparkOS goes into empty space you make on one of your
  drives, Windows stays with its files, and you pick which one to start at power-on. Nothing is
  erased as long as you pick "Share disk with other operating systems" in step 4 of "Install".
  When you're done with Windows, you can give its space to SparkOS later or reinstall on the whole
  drive.

CI installs every installer build next to a Windows disk in a VM. The whole-drive install uses the
installer's standard "Erase data and install" option, which CI doesn't test yet.

What you need: `SparkOS-installer.iso` (one installer for every PC: it checks the graphics card and
installs with Nvidia's driver on a GTX 16, RTX 20 or newer, or with the open drivers on AMD, Intel and
older Nvidia cards; the Nvidia driver is not yet tried on a real Nvidia PC), a 64-bit UEFI firmware, a USB stick of 16 GB or more (it gets erased), and at least 100 GB for SparkOS: a drive of its
own, or free space on a drive. 200 GB or more leaves room for games.

## Before (in Windows, about an hour)

1. **Back up what you can't lose** to somewhere that isn't this PC (an external drive or the
   cloud). On a drive of its own, everything on that drive is erased. Next to Windows, shrinking a
   drive is usually safe, but it is the one step where a mistake costs data.

   **Installing on a drive of its own with no Windows on the PC?** Back up, then skip to "Make the
   USB stick". If Windows stays on another drive for now, do steps 2 and 3 too.
2. **BitLocker / device encryption:** if Windows shows a BitLocker key for the drive you'll
   shrink (Settings > Privacy & security > Device encryption), write the recovery key down from
   account.microsoft.com/devices/recoverykey. Changing the boot menu can make Windows ask for it.
3. **Turn off Fast Startup:** Control Panel > Hardware and Sound > Power Options > "Choose what
   the power buttons do" > "Change settings that are currently unavailable" > untick "Turn on fast
   startup" > Save. With it on, Windows half-hibernates at shutdown, and SparkOS can only read your
   Windows drives, not write to them. (The firmware's own "Fast Boot" is a different setting;
   turn it off only if the boot menu key in step 1 of "Install" doesn't work.)
4. **Next to Windows only: pick the drive** SparkOS goes on and **shrink it:** right-click Start > Disk Management >
   right-click the drive's volume > Shrink Volume. Type how much to free, in MB (204800 is 200 GB),
   and click Shrink. The freed space shows as black "Unallocated". Leave it empty: the installer
   uses it.
   - **Windows offers less than you asked for?** A file it can't move sits near the end of the
     drive. Windows names it: Event Viewer > Windows Logs > Application, the latest "Defrag" entry
     (event 259). If it's `$UsnJrnl` (the drive's change journal, which Windows recreates by
     itself), open Command Prompt as administrator and run `fsutil usn deletejournal /d E:` (your
     drive's letter), then try the shrink again. Game launchers' protected folders (the Xbox app's)
     are the other usual cause: uninstall those games first.

## Make the USB stick

1. Download every file of the release (the ISO comes in parts because GitHub limits each file to
   2 GB) into one folder.
2. On Windows, double-click **`join-iso.cmd`**; on Linux, run `sh join-iso.sh`. It joins the parts
   into `SparkOS-installer.iso` and checks it. It must say **OK**.
3. Write it to the stick with **Rufus** (choose **DD Image mode**; Rufus picks it by itself and says
   so) or **Fedora Media Writer** ("Select .iso file"). Windows may then offer to format the stick
   because it can't read Linux partitions: click Cancel.

## Install (about 20 minutes)

1. Shut down with the stick plugged in, turn on, and press your firmware's **boot menu key** while
   its logo shows (F8 on ASUS boards, F12 on many others, F11 on MSI). Pick the stick's **UEFI:**
   entry.
2. SparkOS starts from the stick and shows a "SparkOS installer" window: click **Install SparkOS**.
3. **Welcome:** your language. **Date and time:** your time zone.
4. **Installation method: the most important screen.**
   - Under **Destination**, click **Change destination** and tick **only** the drive SparkOS goes
     on. Leave every other drive, and the USB stick, unticked. Click **Select**.
   - **A drive of its own:** under **How would you like to install?** pick **Erase data and
     install**. It removes every partition on the selected drive, so check the drive's name and
     size first.
   - **Next to Windows:** pick **Share disk with other operating systems** ("Keep current disk
     layout and use available space, to dual-boot"). Leave **Reclaim additional space** unticked,
     and don't pick Erase data and install. If the installer says there isn't enough free space,
     stop and go back to Windows: the shrink didn't happen. SparkOS makes its own small EFI
     partition and its system partitions in the free space. Your files and Windows aren't touched
     (checked byte for byte in a VM by every installer build).
5. **Storage configuration:** encryption is optional (you'd type its password at every start).
6. **Create Account:** your name, user name and password.
7. **Review and install:** check that the destination is the one drive you picked, then
   **Install**. When it's done, restart and take the stick out.
8. **Secure Boot** can stay on or off: SparkOS runs Fedora's kernel, signed by Fedora, so the
   system starts with no key. The extra kernel modules SparkOS adds (Xbox wireless adapters,
   racing wheels, CPU power sensors, virtual webcam, virtual disc drive) are signed with SparkOS's
   own key, and with Secure Boot on they load only after you enroll it once: after the first start,
   run `spark secureboot enroll` (Spark Welcome's "Check this PC" page says when it's needed and
   has a button for it), choose a one-time password, restart, and confirm in the blue
   MOK screen (Enroll MOK, Continue, Yes, the password, Reboot). `spark secureboot` shows what
   loaded. On the Nvidia image the Nvidia driver is one of these modules: with Secure Boot on and
   the key not enrolled yet, nothing drives the card but the firmware's basic display (that image
   turns nouveau off), so the desktop may not start: if you get the text login, sign in there and
   run `spark secureboot enroll`, or turn Secure Boot off. Enrolling the key and then turning
   Secure Boot on was tried on an ASUS AMD board on 2026-11-30: the modules load. On ASUS
   firmware, Secure Boot is on when Boot > Secure Boot > OS Type is "Windows UEFI mode" ("Other
   OS" means off). With Secure Boot off none of this is needed.

## First start

- The first start takes a little longer than the next ones. Then the sign-in screen, and **Spark Welcome**: your apps and game launchers, files from Windows
  (it reads the Windows drive and never writes to it), and a check of graphics, sound, printers
  and network.
- **Choosing Windows** (next to Windows only): use your firmware's boot menu key and pick "Windows Boot Manager", or set
  the order in the firmware's Boot settings.
- Then [first-day.md](first-day.md), and [switching.md](switching.md) for what replaces which
  Windows app.

## If something goes wrong

- **The PC starts straight into Windows:** use the boot menu key and pick **SparkOS**, or move
  SparkOS first in the firmware's boot order.
- **"bad shim signature" at startup:** the Secure Boot key wasn't enrolled; see step 8 of "Install".
- **The installer picked the wrong graphics driver:** its first window says which one it will
  install ("Graphics: ..."). To choose by hand, start from the stick again, press **e** on
  "Install SparkOS" in the stick's boot menu, add `sparkos.image=sparkos-nvidia` (Nvidia's driver)
  or `sparkos.image=sparkos` (open drivers) at the end of the line that starts with `linux`, and
  press Ctrl+X. Please also open an issue with your card's name, so the check can learn it.
- **A bad update:** at startup, pick the previous version in SparkOS's boot menu. Updates never
  remove the version you had.
- **Windows asks for a BitLocker key:** type the recovery key from step 2 of "Before".
- **Something else broke:** run `spark report` in a terminal, or press **Report a problem** in Spark Monitor's Logs tab. It writes one text file in your home folder with your user name, addresses and serial numbers taken out. Nothing is sent. Read the file, then open a [new issue](https://github.com/Wolklaw/sparkos/issues/new?template=bug_report.yml) and attach it.
