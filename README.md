# MotorMIDI

Play songs on your 3D printer's motors. MotorMIDI turns a MIDI file into G-code: the top note goes on one motor and the bottom note on the other, so the printer plays the melody with a harmony line under it. It works on CoreXY and cartesian (bed slinger) printers.

## Windows app

Download `MotorMIDI.exe` from the latest release and run it. Nothing to install. The exe isn't code-signed, so Windows SmartScreen may warn the first time: click **More info**, then **Run anyway**.

1. **Open MIDI...** and pick a `.mid` file.
2. Untick tracks you don't want. Drums are left out. Tick **Melody** on a track to take the top voice only from it.
3. Set up your printer: kinematics, motor step angle (1.8 or 0.9 degrees) and `rotation_distance`, the bed point to play around and the box size. Keep the box inside your bed.
4. **Preview sound** plays a rough version, so you can pick tracks and octave before printing.
5. **Save G-code...**, upload it to the printer and print it. Clear the bed and watch it while it plays.

Settings are remembered between runs.

If your printer has phase stepping or another quiet stepping feature, it softens the sound. Turn it off in **Before the song** and back on in **After the song**.

## Command line

`midi2gcode.py` does the same thing on any computer with Python 3, no extra packages.

```
python midi2gcode.py song.mid --list                 # see the tracks in the file
python midi2gcode.py song.mid --spm 5 --center 125 125
```

That writes `song.gcode` next to the MIDI file. Upload it and print it like any other file. It homes first, plays at Z20 inside a 100 x 100 mm box around the center you give, and puts the toolhead back in the middle at the end. Clear the bed and watch it while it plays.

## Settings that matter

- `--spm`: full steps per mm on X and Y, which sets the pitch. It is `(360 / step angle) / rotation_distance`: 1.8 degree motors with rotation_distance 40 give 5, 0.9 degree motors give 10. Get it wrong and the song plays in the wrong key.
- `--kinematics corexy` (default) or `cartesian` (bed slingers). On CoreXY the voices go on the A and B belt motors.
- `--center X Y` and `--size W D`: where the toolhead may wander. Keep the box inside your bed.
- Phase stepping or other quiet stepping features soften the sound. Turn them off in `--start` and back on in `--end` if you have them. `--start` and `--end` take G-code; separate lines with `\n`.

## Picking the parts

Files with a full band can sound busy, because the converter takes the highest and lowest notes sounding at each moment across every track it uses. Drums (channel 10) are always left out. To pick parts:

- `--tracks 2,3` uses only those tracks.
- `--channels 1,4` uses only those MIDI channels.
- `--melody-tracks 2` takes the top voice from track 2 and the bottom voice from the other tracks you use.
- `--transpose 12` moves everything up an octave. Without it, the song is moved by whole octaves to fit what the motors can play.
- `--tempo 1.2` plays it faster, `--seconds 30` stops after 30 seconds.

## What files work

MIDI (`.mid`, `.midi`, `.rmi`). Audio files (mp3, wav) don't hold notes, so they don't work directly. You can turn audio into MIDI first with an audio-to-MIDI tool, which works best on simple recordings like a single piano.

Only use music you have the right to use and share.
