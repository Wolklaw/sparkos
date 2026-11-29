"""Spark Torrent: downloads magnet links and .torrent files with libtorrent. SparkOS's handler for
magnet: links and .torrent files, so a click in Soot lands here. One window per user: a second
start hands its links to the window already open.
"""

APP_NAME = "Spark Torrent"
APP_SLUG = "spark-torrent"       # command, folders, log names
APP_CLASS = "SparkTorrent"       # X11 window class, matched by the desktop file
APP_ID = "dev.wolklaw.SparkTorrent"
VERSION = "0.1.0"
