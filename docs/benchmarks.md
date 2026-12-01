# SparkOS vs Windows 11: game benchmarks

Same PC, same game, same in-game settings, booted into one system and then the other. These are one person's runs on one PC, not a lab test.

## The PC

- Ryzen 7 7800X3D, Radeon RX 6800 XT, 2560x1440 monitor at 180 Hz
- Windows 11 and SparkOS on the same machine (dual boot)
- SparkOS for Spider-Man 2 and the Bazzite-base runs: image 45.20261117.1, kernel 7.3.4, Mesa 26.2.7, Plasma session
- SparkOS for Clair Obscur: image 45.20261128.0, kernel 7.3.6, Mesa 26.2.7, Spark session
- SparkOS for the Spider-Man 2 runs with VRR: image 45.20261130.0, kernel 7.3.6, Mesa 26.2.7, Spark session
- Steam (Flatpak) with Proton Experimental 11.0 on all three SparkOS images

## Results

### Marvel's Spider-Man 2

The same 90-second run in the game, HDR on in the game on both systems.

| | Windows 11 | SparkOS | Difference |
|---|---|---|---|
| Average FPS | 78.6 | **92.4** | **+18%** |
| 1% lows | 48.4 | **62.6** | **+29%** |
| Runs | 3 (21 Nov 2026) | 2 (22 Nov 2026) | |

Per run, average FPS (1% low):

- Windows 11: 79.3 (46.0), 78.1 (50.3), 78.5 (48.8)
- SparkOS, HDR on: 93.0 (63.1), 91.7 (62.0)

Extra SparkOS runs on the same evening, to see what HDR costs:

- HDR off on the desktop and in the game: 92.6 (63.0), 93.3 (63.7), 92.4 (61.4), so 92.8 on average. HDR on or off makes no measurable difference.
- Four earlier runs (desktop HDR on, game HDR off) averaged 91.6. Their lows aren't counted: the game was alt-tabbed during those runs.

**Again on 30 Nov 2026, with VRR.** Four more SparkOS runs of the same route, on the Spark session with VRR on (the compositor log shows adaptive sync on for the whole time the game was fullscreen). HDR was off: the game ran without gamescope, so it couldn't turn HDR on. Game version 2.810.

| | Windows 11 | SparkOS, VRR on | Difference |
|---|---|---|---|
| Average FPS | 78.6 | **93.3** | **+19%** |
| 1% lows | 48.4 | **60.0** | **+24%** |
| Runs | 3 (21 Nov 2026) | 4 (30 Nov 2026) | |

Per run, average FPS (1% low): 92.4 (55.6), 91.8 (61.3), 97.8 (61.6), 91.0 (61.6).

- The first run, started about a minute and a half after the game launched, has two hitches (50 ms at 10 seconds, 37 ms at 41 seconds), which pull its 1% low down. The other three have no frame over 22 ms.
- The third run went faster between 50 and 70 seconds (112 to 116 FPS, where the other three were at 86 to 93). Without it the average is 91.7.

So VRR and the move from Plasma to the Spark session changed nothing measurable in the frame rate: these runs land where the 22 Nov ones did.

### Clair Obscur: Expedition 33

The same route on every run: walk to a boss, skip the cutscene, then the fight until the 90-second recording ends. Same install on both systems (the game folder is shared), graphics as set in the game: FSR at Native AA with FSR 3 frame generation, Epic and High presets, no FPS cap. Because frame generation is on, the FPS counts include generated frames on both systems.

Each run is split at the cutscene, so the cutscene's loading freeze doesn't count in the walk or the fight. Three runs per system, numbers are the average of the three.

**Boss fight** (about 60 seconds per run)

| | Windows 11 | SparkOS | Difference |
|---|---|---|---|
| Average FPS | 76.4 | **78.0** | +2% (a tie) |
| 1% lows | 43.5 | **57.6** | **+32%** |
| 0.1% lows | 20.6 | **51.2** | **+149%** |
| Worst frame | 50 to 55 ms | **20 to 21 ms** | |

**Walk to the boss** (about 22 seconds per run)

| | Windows 11 | SparkOS | Difference |
|---|---|---|---|
| Average FPS | 90.7 | 89.9 | -1% (a tie) |
| 1% lows | 47.6 | **59.8** | **+26%** |

**Cutscene skip:** the game freezes for a moment when the cutscene loads and when it's skipped, on both systems. The longest freeze was 183 to 252 ms on Windows and 108 to 164 ms on SparkOS.

The average frame rate is the same. The difference is in smoothness: Windows shows a frame of 50 ms or more every so often during the fight, SparkOS never goes past 21 ms.

Per run, fight average FPS (1% low, 0.1% low):

- Windows 11 (21 Nov 2026): 78.1 (45.6, 20.7), 76.1 (41.7, 19.6), 75.1 (43.1, 21.5)
- SparkOS (28 Nov 2026): 78.0 (56.4, 49.9), 78.3 (58.5, 52.3), 77.6 (57.8, 51.3)

A fourth Windows run isn't counted: the walk took 6 seconds longer, so the recording ended earlier in the fight and covers a different part of it. Its fight numbers were 84.4 average, 46.5 1% low, 20.2 0.1% low, 53 ms worst frame.

**Bazzite base vs today's base.** Three more SparkOS runs from 22 Nov 2026, when SparkOS was still built on Bazzite (kernel 7.3.4-ogc, Plasma session), give the same result: fight 77.8 average, 57.4 1% low, 50.8 0.1% low, 20 to 21 ms worst frame; walk 89.1 average, 61.4 1% low. Moving to the Fedora Kinoite base, a stock kernel and the Spark session changed nothing measurable.

## How it was measured

- **Recording:** PresentMon on Windows, MangoHud on SparkOS (set up and started with Spark Bench). Both log the time of every frame.
- **Same math for both:** Spider-Man 2 runs are cut to the stretch from 5 to 80 seconds, so loading and the menu at the end don't count. Clair Obscur runs are split at the cutscene as described above. Average FPS is frames divided by time. The 1% low is the average of the slowest 1% of frames, as frame rate; the 0.1% low is the same for the slowest 0.1%.
- **HDR on SparkOS:** Proton Experimental 11 has no Wayland driver, so the game can't turn on HDR by itself. The HDR runs went through gamescope (`gamescope -W 2560 -H 1440 -r 180 -f --hdr-enabled -- env ENABLE_GAMESCOPE_WSI=1 DXVK_HDR=1 %command%`). The game rendered in HDR, but the picture looked gray on the desktop: the hand-off from gamescope to KDE isn't right yet. That doesn't change the frame rate.

## Limits

- One PC, an all-AMD one. Results on NVIDIA or Intel graphics, or other games, may differ.
- Two to four runs per setup. Run-to-run spread was about 2 FPS on SparkOS, apart from one 30 Nov Spider-Man 2 run that came out 6 FPS above the others.
- The Windows GPU driver version wasn't noted.
- **VRR was on for Windows only, except in the 30 Nov Spider-Man 2 runs.** Windows ran with FreeSync, while the other SparkOS runs above were made before SparkOS turned on VRR (adaptive sync) for fullscreen games; that came on 2026-11-30 ([#184](https://github.com/Wolklaw/sparkos/pull/184)). The frame-time numbers come from the game's side and barely depend on VRR, but what you see does: without VRR, a frame that misses the monitor's 180 Hz beat waits for the next one. The owner noticed Clair Obscur was smoother on SparkOS the evening VRR came on. The Spider-Man 2 runs were made again with VRR on 30 Nov 2026 (above) and gave the same numbers. The Clair Obscur runs can't be repeated as they were (that save is past the story boss), so they weren't re-recorded.
