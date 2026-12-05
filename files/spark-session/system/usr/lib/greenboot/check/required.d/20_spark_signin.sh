#!/bin/sh
# greenboot required check: this boot is good only if the Spark sign-in screen came up (or a
# session is already running). If it did not within 90 seconds, or greetd had to fall back to the
# text sign-in, this fails; after 3 such boots greenboot rolls back to the previous version.
#
# Nothing waits for this: greetd and the sign-in screen start on their own, in parallel. Only
# boot-complete.target (greenboot's "good boot" mark) waits. A boot that is good returns at once.
#
# On a PC that does not use greetd as its sign-in, there is nothing to check and this passes.
exec /usr/libexec/spark-session-guard health 90
