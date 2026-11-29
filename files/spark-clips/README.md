# Spark Clips

Instant replay for games on SparkOS. Version 0.3.0. It is an optional Spark app: install it from Spark
Store, or per user with `install.sh --user`.

While the replay buffer is on, Spark Clips keeps the last 15, 30, 60, 120 or 300 seconds of one monitor,
encoded on the GPU. Press **Meta+Alt+G** and those seconds become a clip in `~/Videos/Clips/<Game>/`, with a
notification that has Open and Show in folder.

## What it does

- Replay buffer in `/dev/shm`, as 1 second MPEG-TS pieces that are deleted by age. Nothing is written to the
  disk until you save.
- System sound on by default. Microphone off by default; when on it is a second audio track, so you can mute
  it later without recording again.
- Encoding through VA-API (H.264 by default, HEVC if you pick it). Without a GPU encoder it falls back to
  openh264, then x264. No AV1.
- "Only while a game is running" (on by default). A game is a Steam game, a Wine or Proton process, a
  GameMode client, or a Lutris or Heroic game. Outside a game nothing is recorded.
- A clip library with thumbnails: play, trim (lossless, no re-encode), rename, copy the file, delete to the
  trash, open the folder.
- `spark-clips --save` saves a clip from a terminal or a script. `spark-clips --status` prints what the
  service is doing (`--json` for a script). Exit codes: 0 fine, 1 a problem, 2 the service is not running.
- Vertical copies for TikTok, YouTube Shorts and Instagram Reels (see below).
- English and French.

## Vertical videos

Pick a clip in the library and press **Vertical**, or run `spark-clips --vertical FILE`. It makes a new
1080x1920 (9:16) MP4 next to the clip, called `<name> vertical.mp4` (then `vertical 2`, and so on: it never
overwrites). The original stays.

- **Crop** (the default) fills the phone with a 9:16 slice of the picture. The slider, or `--position`
  from 0 (left edge) to 1 (right edge), moves the slice.
- **Fit** keeps the whole picture across the middle, on a blurred and darkened copy of itself.
- The window shows a preview of the framing and has Start and End sliders. On the command line,
  `--from` and `--to` take seconds. The cut is exact to the frame.
- System sound is kept. If the clip has a microphone track, `--mic` (or the "Mix in the microphone" box)
  mixes it in.
- `--output FILE` writes somewhere else.

```
spark-clips --vertical ~/Videos/Clips/Game/clip.mp4 --from 44.3 --to 47.3
spark-clips --vertical clip.mp4 --mode fit
```

Unlike a trim, this re-encodes the picture (its shape changes): H.264 on the GPU (`vah264enc`), else
OpenH264, else x264, at most 60 frames a second, with AAC sound. The window shows the progress.

## Shorts

A short joins several moments from your clips into one 1080x1920 video, with an optional title card and end
card and your own music under it.

- Pick a clip, Ctrl+click more clips, and press **Short**. While the window is open, **Add the selected clip**
  puts another clip at the end. The same clip can be used more than once.
- For each moment: its start and end, Crop or Fit (and the slice position for Crop), a caption across the
  top, and the microphone if the clip has one. Up and Down change the order. A phone-shaped preview shows the
  framing and the caption.
- **Title card** (with an optional line under it) at the start, **end card** at the end. Leave them empty
  for none. They tear in the same magenta/cyan glitch as the app.
- **Music**: choose an audio file of your own. There is no built-in music. The game sound plays over the
  moments, the music is turned down under it and comes back up over the cards, then fades out. The two
  sliders set each level. With no music file, only the game sound is used.
- It is saved next to the first clip as `<title> short.mp4` (or `<first clip> short.mp4` with no title),
  then `short 2`, and so on: it never overwrites. At most 20 moments, each 0.5 s at least.

On the command line, `--short` takes whole clips, or one JSON plan with every setting:

```
spark-clips --short a.mp4 b.mp4 --mode fit --title "Best of the week" --end "wolklaw.dev" --music song.ogg
spark-clips --short plan.json
```

```json
{"title": "Expedition 33", "subtitle": "first hour", "end": "Made on SparkOS",
 "music": "~/Music/track.ogg", "game_level": 0.7, "music_level": 0.8,
 "moments": [{"file": "~/Videos/Clips/Game/clip.mp4", "from": 12.0, "to": 16.5,
              "mode": "crop", "position": 0.5, "caption": "Perfect parry", "mic": false}]}
```

There is no free timeline, no keyframes and no effects: a short is moments in order, with cards and music.

## How it works

A systemd user service (`spark-clips.service`) holds the buffer and listens on a control socket in
`$XDG_RUNTIME_DIR`. The window, `--save` and the shortcut all talk to it. The shortcut is the compositor's: it binds Super+Alt+G to `spark-clips --save` itself, and `bind Super+Alt+g none` in its config turns that off.

The screen comes from the desktop's screen-share portal (xdg-desktop-portal ScreenCast) and PipeWire. The
first time, the portal asks which screen to share: click it once. Spark Clips keeps the permission, so later
starts do not ask. A start that nobody is watching never opens that dialog; the window shows "Set up the
screen" until you do.

## Limits

- **HDR is not supported.** Record an SDR screen or turn HDR off for the game.
- The screen is the one you pick in the portal dialog. There is no setting for it in the window, and no
  "follow the game" yet.
- A trim keeps whole frames from the keyframe before your start point, so it can start up to about a second
  early. A trim never re-encodes a clip; only a vertical copy does.
- A save leaves out the newest second, the one still being written.
- The buffer lives in memory: 5 minutes at a high bit rate can take several gigabytes. The window shows the
  estimate and turns it gold when it would not fit, and the service then says so instead of starting.
- Capturing costs some frame rate. How much on a real game is not measured yet.

## What was tried, and how

CI and the test suite have no game, no screen share and no GPU, so `SPARK_CLIPS_FAKE=1` replaces the screen
and the sound with a test pattern and a test tone. With that, the real pieces run: the encoder, the MPEG-TS
buffer and its pruning, joining pieces into an MP4, the trim, thumbnails, the service and its socket, the
window, and the French text widths. The GPU encoder (`vah264enc`) and `openh264enc` were tried on the
owner's PC that way.

The vertical export was run from the command line on real 2560x1440 game clips on the owner's PC, in crop
mode, for the SparkOS trailer. The tests run crop, fit and a bad range on a small test clip.

Not tried yet: the portal dialog with a real screen, a real game, the frame-rate cost, the key press on a
booted SparkOS, game detection against real processes, and the microphone track.

## Tests

```
cd files/spark-clips
python3 -m unittest discover -s tests -v
SPARK_LANG=fr python3 -m unittest discover -s tests -v
spark-clips --self-test
```

The window tests need a display (CI uses Xvfb) and skip without one. The service tests need GStreamer and an
H.264 encoder and skip without them.

## Install and remove

```
bash install.sh --user                 # no root
bash install.sh --user --uninstall
sudo bash install.sh --deps            # the whole system, on Fedora
```

Uninstalling stops the service. Your clips, settings (`~/.config/spark-clips`) and log
(`~/.local/state/spark-clips`) stay.
