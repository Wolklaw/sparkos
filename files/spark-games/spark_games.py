#!/usr/bin/env python3
"""Spark Games launcher: spark-games runs this."""
import sys

if __name__ == "__main__":
    # the --track helper runs for the whole game: don't load the window code for it
    if len(sys.argv) == 3 and sys.argv[1] == "--track":
        from sparkgames.launch import track_main
        sys.exit(track_main(sys.argv[2]))
    from sparkgames.app import main
    sys.exit(main())
