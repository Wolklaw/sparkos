# Installing SparkOS

There are two ways to install it:

- **A drive of its own.** SparkOS takes a whole drive and erases it. This is the way to go when
  SparkOS is going to be your only system, or when Windows is on another drive.
- **Next to Windows, while you move over.** SparkOS goes into empty space you make on one of your
  drives, Windows stays with its files, and you pick which one to start at power-on. Nothing is
  erased as long as you pick "Install next to what is there, in free space" on the Disk page
  (step 5 of "Install"), or shrink a Windows partition with "Make room" and keep the others.
  When you're done with Windows, you can give its space to SparkOS later or reinstall on the whole
  drive.

CI walks the installer window on every build, in a VM with a Windows-style disk. It picks "Make
room", shrinks the NTFS partition, installs, and boots the installed disk to the sign-in screen with
the look that was picked. Not tested yet: the window's whole-disk and free-space choices, an
encrypted install, Save logs and Close (see the end of "Install").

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

## Install (about 10 to 20 minutes)

The installer is one window, Spark Install, full screen. Next goes on, Back goes back. The pages
come in this order: Welcome, Keyboard, Time zone, Disk, Account, Look, Review, Progress, Done.

| ![The Disk page with Make room chosen](screenshots/spark-install-en-dark-glitch-disk.png) | ![The Look page](screenshots/spark-install-en-dark-glitch-look.png) |
|---|---|
| ![The Review page before Install](screenshots/spark-install-en-dark-glitch-review.png) | ![The Done page](screenshots/spark-install-en-dark-glitch-done.png) |

The pictures are the window as the installer's screenshot test draws it (the default look, dark with
the glitch on), with recorded disk data from the spike, not a real install. The French Disk page:
![The Disk page in French](screenshots/spark-install-fr-dark-glitch-disk.png)

1. Shut down with the stick plugged in, turn on, and press your firmware's **boot menu key** while
   its logo shows (F8 on ASUS boards, F12 on many others, F11 on MSI). Pick the stick's **UEFI:**
   entry.
2. SparkOS starts from the stick and opens the **SparkOS installer** window.
3. **Welcome:** the installer's language and the system's language, and the graphics check: it
   says which image it will install. The start checks are here too. UEFI and enough memory are
   needed to go on, and the page says what's missing. If BitLocker is on a disk in this PC, the
   page says so: disconnect that drive, turn BitLocker off in Windows, or delete the partition,
   then go on. **Edit partitions** opens GParted to change partitions by hand. When you close
   GParted, the Disk page reads the new layout again.
4. **Keyboard** and **Time zone:** your keyboard layout, and your time zone (search for a city).
5. **Disk: the most important page.** Tick **only** the disk SparkOS goes on. Then pick one of
   three choices:
   - **Use the whole disk (erases everything on it).** Every partition on that disk is erased.
     Check the disk's name and size first.
   - **Install next to what is there, in free space.** SparkOS goes into the unused space on the
     disk. This choice appears only when the disk has free space. Your partitions don't change.
   - **Make room: shrink or delete partitions.** A partition that can shrink gets a slider: the
     lowest it goes is the smallest its files allow. Tick **Delete this partition** for a
     partition you don't need. A partition that Windows says can't shrink further can only be
     deleted. A partition with BitLocker on can't be changed on this page: turn BitLocker off in
     Windows first.

   The page shows what will be erased and what will be shrunk. When you press Next, it checks the
   disks again: if they changed since you chose, it says so and asks you to check your choices.
6. **Account:** your name, a user name (lowercase, starts with a letter), and a password of at
   least 8 characters, typed twice.
7. **Look:** Dark or Light, and the **Glitch** switch: the magenta and cyan slip on the headings,
   or off for a plain look. The installer changes at once, and the same look goes to the new
   system.
8. **Review:** the list of what the install does. The lines under "Erases or changes data" come
   first. Check that the disk is the one you picked, then press **Install**.
9. **Progress** shows each step. Keep the PC on until it is done. **Done** says to take the USB
   stick out, then press **Restart**.
10. **Secure Boot** can stay on or off: SparkOS runs Fedora's kernel, signed by Fedora, so the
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
- **"bad shim signature" at startup:** the Secure Boot key wasn't enrolled; see step 10 of "Install".
- **The installer picked the wrong graphics driver:** its first window says which one it will
  install ("Graphics: ..."). To choose by hand, start from the stick again, press **e** on
  "Install SparkOS" in the stick's boot menu, add `sparkos.image=sparkos-nvidia` (Nvidia's driver)
  or `sparkos.image=sparkos` (open drivers) at the end of the line that starts with `linux`, and
  press Ctrl+X. Please also open an issue with your card's name, so the check can learn it.
- **A bad update:** at startup, pick the previous version in SparkOS's boot menu. Updates never
  remove the version you had.
- **Windows asks for a BitLocker key:** type the recovery key from step 2 of "Before".
- **The installer stops with a message:** the Failed page shows the message and the log files,
  and has Restart. Its **Save logs** button and the Close button are not tested yet on a real
  install.
- **Something else broke:** run `spark report` in a terminal, or press **Report a problem** in Spark Monitor's Logs tab. It writes one text file in your home folder with your user name, addresses and serial numbers taken out. Nothing is sent. Read the file, then open a [new issue](https://github.com/Wolklaw/sparkos/issues/new?template=bug_report.yml) and attach it.
