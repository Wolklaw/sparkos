# Spark Torrent

Download magnet links and `.torrent` files. Click a magnet link in Soot (or any browser), open a `.torrent` file from Spark Files, or paste a link into the window. Spark Torrent shows the name, size and folder, then downloads. Each download can be paused, resumed, shown in its folder, or removed, with or without its files.

It is an optional Spark app: not in the SparkOS image, installed per user without root from Spark Store. The image carries the library it needs (libtorrent's Python module, `rb_libtorrent-python3`).

It follows the PC's language: French when the system language is French, English otherwise; `SPARK_LANG=fr` or `SPARK_LANG=en` picks one for a single run.

## What it does

- **One window.** Opening a second link while Spark Torrent runs hands it to the open window instead of starting another copy.
- **Before a download:** a box with the name, the size, the free space on the drive and the save folder, which you can change for that download. A `.torrent` file with several files shows its folder tree with a search box, so you can tick only the files you want. Download stays off while the chosen files don't fit on the drive.
- **Magnet links** start with no files chosen: nothing is written to the disk until the file list arrives from peers and you pick what to get in the same tree. If you close that box, the download waits in the list as "Choose files". The **Files** button (or right-click) changes the choice later for any download.
- Turn the box off in Settings to start downloads directly. A magnet link then gets all its files, if they fit in the free space; otherwise it still asks.
- **The list:** name, size, progress, state, speeds, peers, ratio and time left. Right-click or the toolbar for pause, resume, show in folder, remove, and remove with files (asks first).
- **Settings:**
  - The save folder (Downloads by default).
  - When to stop sharing: when done, at a ratio of 1× (default), at 2×, or never.
  - Download and upload limits.
  - The port, 51413.
- **Closing the window stops every transfer.** They carry on the next time you open it. There is no tray icon and nothing runs in the background.

## Drives without sparse files

libtorrent writes into each file at the position of every piece it receives. On NTFS (and exFAT) a write far into a big file makes the drive fill everything before it with zeros, so a large torrent can tie up the disk and the window for a long time. Choose only the files you need, or download to a Linux (ext4, btrfs, xfs) folder.

## Network

- Spark Torrent uses DHT, local peer discovery, UPnP and NAT-PMP. It listens on port 51413.
- The SparkOS firewall blocks peers who connect first. Downloads still work, sometimes more slowly.
- The **Spark Torrent** rule in Spark Firewall opens the port; it's off by default. The rule is `/usr/lib/firewalld/services/spark-torrent.xml`.
- Anyone in the same swarm can see your IP address. That's how BitTorrent works.

## Opening links

`install.sh --user` makes Spark Torrent the app for magnet links and `.torrent` files, unless you already picked another app for them; that choice is kept. Uninstalling removes only Spark Torrent's own lines from `~/.config/mimeapps.list`.

## Install

Per user, no root (SparkOS):

```
bash install.sh --user
bash install.sh --user --uninstall
```

System-wide, with its dependencies (Python 3, Tk, libtorrent, xdg-utils) on Fedora:

```
sudo bash install.sh --deps
```

`spark-torrent --self-test` checks Python, Tk, libtorrent and the French text. It also makes a small torrent and reads it back, without a display or the network.

Files:

- Settings: `~/.config/spark-torrent/`
- Download list and resume data: `~/.local/share/spark-torrent/`
- Log: `~/.local/state/spark-torrent/`

Uninstalling keeps all three, and everything you downloaded.

## Tests

The tests transfer only between two libtorrent sessions on 127.0.0.1, never over the internet.

```
python3 -m unittest discover -s tests
SPARK_LANG=fr python3 -m unittest discover -s tests
```

The UI tests need a display (`xvfb-run -a`); they skip without one.
