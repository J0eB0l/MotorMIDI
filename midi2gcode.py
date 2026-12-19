#!/usr/bin/env python3
# MotorMIDI
#
# Copyright (C) 2026 J0eB0l
#
# This file may be distributed under the terms of the GNU GPLv3 license.
"""
midi2gcode: turn a MIDI file into G-code that plays it on a 3D printer's X and Y motors.

The top note of the music goes on one motor and the bottom note on the other, so you hear a
melody with a harmony line under it. Pitch comes from how fast each motor steps, so the printer
really plays the notes; the toolhead just wanders around a box on the bed while it does.

Needs only Python 3, no extra packages.

    python3 midi2gcode.py song.mid                      # writes song.gcode
    python3 midi2gcode.py song.mid --list               # show the tracks and channels in the file
    python3 midi2gcode.py song.mid --spm 5 --center 135 165 -o song.gcode

Common options:
  --kinematics corexy|cartesian   corexy (default): voices on the A and B belt motors.
                                  cartesian (bed slingers, i3 style): voices on the X and Y motors.
  --motor 1.8|0.9  step angle of the X/Y motors (default 1.8). Most printers use 1.8 degree
                   motors; many CoreXY kits offer 0.9 degree ones. This sets the pitch.
  --rotation-distance N   rotation_distance of X/Y in your printer config (default 40)
  --spm N          full steps per mm on X and Y, instead of --motor and --rotation-distance
  --center X Y     bed point to play around (default 125 125)
  --size W D       size of the box the toolhead may use (default 100 100). Keep it inside your bed.
  --z Z            height to play at (default 20)
  --tracks 1,3     only use these tracks (numbers from --list)
  --channels 1,2   only use these MIDI channels (1-16, from --list). Drums (channel 10) are
                   always left out.
  --melody-tracks 2   take the top voice from these tracks only and the bottom voice from the rest
  --transpose N    move every note N semitones (12 = one octave up). Without it the song is moved
                   by whole octaves to fit what the motors can play.
  --tempo F        speed the song up (1.2) or slow it down (0.8)
  --max-speed V    fastest a motor may run, mm/s (default 400). Notes above it drop an octave.
  --min-freq F     lowest note to play, Hz (default 80). Lower notes go up an octave.
  --start "..."    G-code to run after homing, before the song (e.g. "SET_VELOCITY_LIMIT ACCEL=10000")
  --end "..."      G-code to run after the song
  --no-home        do not add G28 (the printer must already be homed)
  --seconds N      stop after N seconds of music
"""
import argparse
import math
import os
import struct
import sys

class MidiError(Exception):
    """A file or a choice that cannot be turned into music."""


DRUM_CHANNEL = 9            # MIDI channel 10, counted from 0
GAP_MS = 10                 # pause before a repeated note so it is heard twice
MIN_SLICE = 0.03            # shorter pieces are merged into the one before
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def note_name(n):
    return f"{NAMES[n % 12]}{n // 12 - 1}"


def note_freq(n):
    return 440.0 * 2 ** ((n - 69) / 12)


# ---------------------------------------------------------------- MIDI reading

def read_varlen(data, pos):
    value = 0
    while True:
        b = data[pos]
        pos += 1
        value = (value << 7) | (b & 0x7F)
        if not b & 0x80:
            return value, pos


def read_midi(path):
    """Return (ticks_per_quarter, tracks, tempo_map, track_names). Each track is a list of
    (tick, kind, channel, note) with kind 'on' or 'off'. tempo_map is [(tick, us_per_quarter)]."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:4] == b'RIFF':                     # RMID wrapper
        i = data.find(b'MThd')
        if i < 0:
            raise MidiError("Not a MIDI file (audio files like wav or mp3 will not work, convert them to MIDI first).")
        data = data[i:]
    if data[:4] != b'MThd':
        raise MidiError("Not a MIDI file (it has to be .mid or .midi; audio files like mp3 will not work).")
    hlen = struct.unpack('>I', data[4:8])[0]
    fmt, ntracks, division = struct.unpack('>HHH', data[8:14])
    if division & 0x8000:
        raise MidiError("This MIDI file uses SMPTE timing, which is not supported.")
    if fmt == 2:
        raise MidiError("MIDI format 2 (separate songs in one file) is not supported.")
    pos = 8 + hlen
    tracks, names, tempos = [], [], []
    while pos < len(data) and len(tracks) < ntracks:
        cid = data[pos:pos + 4]
        clen = struct.unpack('>I', data[pos + 4:pos + 8])[0]
        chunk = data[pos + 8:pos + 8 + clen]
        pos += 8 + clen
        if cid != b'MTrk':
            continue
        events, name = [], ''
        p, tick, status = 0, 0, 0
        while p < len(chunk):
            delta, p = read_varlen(chunk, p)
            tick += delta
            b = chunk[p]
            if b == 0xFF:
                mtype = chunk[p + 1]
                mlen, p = read_varlen(chunk, p + 2)
                body = chunk[p:p + mlen]
                p += mlen
                if mtype == 0x51 and mlen == 3:
                    tempos.append((tick, (body[0] << 16) | (body[1] << 8) | body[2]))
                elif mtype == 0x03 and not name:
                    name = body.decode('latin-1', 'replace').strip()
                elif mtype == 0x2F:
                    break
                continue
            if b in (0xF0, 0xF7):
                slen, p = read_varlen(chunk, p + 1)
                p += slen
                continue
            if b & 0x80:
                status = b
                p += 1
            kind, ch = status & 0xF0, status & 0x0F
            if kind in (0xC0, 0xD0):
                p += 1
                continue
            d1, d2 = chunk[p], chunk[p + 1]
            p += 2
            if kind == 0x90 and d2 > 0:
                events.append((tick, 'on', ch, d1))
            elif kind == 0x80 or (kind == 0x90 and d2 == 0):
                events.append((tick, 'off', ch, d1))
        tracks.append(events)
        names.append(name)
    tempos.sort()
    if not tempos or tempos[0][0] > 0:
        tempos.insert(0, (0, 500000))
    return division, tracks, tempos, names


def tick_to_seconds(division, tempos):
    """Return a function that turns a tick into seconds, following tempo changes."""
    points = []                                 # (tick, seconds at that tick, us per quarter)
    secs = 0.0
    for i, (tk, us) in enumerate(tempos):
        if i:
            ptk, _, pus = points[-1]
            secs += (tk - ptk) * pus / 1e6 / division
        points.append((tk, secs, us))

    def conv(tick):
        lo = 0
        for i, pt in enumerate(points):
            if pt[0] <= tick:
                lo = i
            else:
                break
        tk, s, us = points[lo]
        return s + (tick - tk) * us / 1e6 / division
    return conv


# ---------------------------------------------------------------- turning notes into two voices

def collect_notes(path, args):
    division, tracks, tempos, names = read_midi(path)
    conv = tick_to_seconds(division, tempos)
    want_tracks = parse_list(args.tracks)
    want_channels = parse_list(args.channels)
    melody_tracks = parse_list(args.melody_tracks)
    notes = []                                  # (start, end, pitch, is_melody_source)
    for ti, events in enumerate(tracks, 1):
        if want_tracks and ti not in want_tracks:
            continue
        open_notes = {}
        for tick, kind, ch, n in events:
            if ch == DRUM_CHANNEL or (want_channels and ch + 1 not in want_channels):
                continue
            key = (ch, n)
            if kind == 'on':
                open_notes.setdefault(key, []).append(tick)
            elif open_notes.get(key):
                start = open_notes[key].pop(0)
                if tick > start:
                    src = (ti in melody_tracks) if melody_tracks else None
                    notes.append((conv(start), conv(tick), n, src))
    if not notes:
        raise MidiError("No notes found with those track and channel choices (try --list).")
    scale = 1.0 / args.tempo
    return [(s * scale, e * scale, n, src) for s, e, n, src in notes]


def two_voices(notes, split_sources):
    """Cut the song wherever a note starts or stops; in each piece take the top and bottom notes.
    Returns [(start, end, top, bottom, top_struck, bottom_struck)], a voice None while silent."""
    times = sorted({t for s, e, _, _ in notes for t in (s, e)})
    starts = {}
    for s, e, n, src in notes:
        starts.setdefault(round(s, 6), set()).add(n)
    pieces = []
    for a, b in zip(times, times[1:]):
        mid = (a + b) / 2
        sounding = [(n, src) for s, e, n, src in notes if s <= mid < e]
        if split_sources:
            mel = [n for n, src in sounding if src]
            rest = [n for n, src in sounding if not src]
            top = max(mel) if mel else None
            bottom = max(rest) if rest else None
        else:
            ps = sorted({n for n, _ in sounding})
            top = ps[-1] if ps else None
            bottom = ps[0] if len(ps) > 1 else None
        struck = starts.get(round(a, 6), set())
        pieces.append([a, b, top, bottom, top in struck, bottom in struck])
    # merge tiny pieces (chord notes that start a hair apart) into the one before
    merged = []
    for p in pieces:
        if merged and (p[1] - p[0] < MIN_SLICE or (p[2:4] == merged[-1][2:4] and not (p[4] or p[5]))):
            merged[-1][1] = p[1]
        else:
            merged.append(p)
    return merged


def fit_pitch(pieces, args):
    """Pick a transpose so the song sits in what the motors can play, then fold stray notes."""
    lo_f, hi_f = args.min_freq, args.max_speed * args.spm
    used = [n for p in pieces for n in p[2:4] if n is not None]
    if args.transpose is not None:
        shift = args.transpose
    else:
        best = None
        for octs in range(-4, 5):
            sh = 12 * octs
            inside = sum(1 for n in used if lo_f <= note_freq(n + sh) <= hi_f)
            # most notes in range first, then the shift that keeps the song lowest (quieter, smoother)
            score = (inside, -abs(octs))
            if best is None or score > best[0]:
                best = (score, sh)
        shift = best[1]
    folded = 0

    def fold(n):
        nonlocal folded
        if n is None:
            return None
        n += shift
        moved = False
        while note_freq(n) > hi_f:
            n -= 12
            moved = True
        while note_freq(n) < lo_f:
            n += 12
            moved = True
        folded += moved
        return n
    for p in pieces:
        p[2], p[3] = fold(p[2]), fold(p[3])
    return shift, folded


# ---------------------------------------------------------------- G-code

def motor_moves(pieces, args):
    """Yield G-code lines for the song. Each piece is one or more moves where both voice motors
    run at their note's speed; directions are picked to stay inside the box, near its center."""
    cx, cy = args.center
    hw, hd = args.size[0] / 2, args.size[1] / 2
    box = (cx - hw, cx + hw, cy - hd, cy + hd)
    corexy = args.kinematics == 'corexy'
    x, y = cx, cy
    max_leg = min(hw, hd) * 0.8                 # longest single move, mm
    total = 0.0
    lines = []
    for a, b, top, bottom, top_struck, bot_struck in pieces:
        if args.seconds and a >= args.seconds:
            break
        dur = b - a
        if (top_struck or bot_struck) and lines and lines[-1].startswith('G1'):
            lines.append(f"G4 P{GAP_MS}")
            dur = max(dur - GAP_MS / 1000, 0.005)
        va = note_freq(top) / args.spm if top is not None else 0.0
        vb = note_freq(bottom) / args.spm if bottom is not None else 0.0
        if va == 0 and vb == 0:
            lines.append(f"G4 P{max(1, round(dur * 1000))}")
            total += dur
            continue
        # tool speed of one move, and how far the toolhead travels per second
        if corexy:
            tool_v = math.sqrt((va * va + vb * vb) / 2)
        else:
            tool_v = math.sqrt(va * va + vb * vb)
        legs = max(1, math.ceil(tool_v * dur / max_leg))
        dt = dur / legs
        for _ in range(legs):
            best = None
            for sa in (1, -1):
                for sb in (1, -1):
                    da, db = sa * va * dt, sb * vb * dt
                    if corexy:
                        nx, ny = x + (da + db) / 2, y + (da - db) / 2
                    else:
                        nx, ny = x + da, y + db
                    if box[0] <= nx <= box[1] and box[2] <= ny <= box[3]:
                        score = (nx - cx) ** 2 + (ny - cy) ** 2
                        if best is None or score < best[0]:
                            best = (score, nx, ny)
            if best is None:                    # cannot happen with max_leg inside the box
                best = (0, x, y)
            _, x, y = best
            lines.append(f"G1 X{x:.4f} Y{y:.4f} F{60 * tool_v:.2f}")
        total += dur
    return lines, total


def parse_list(s):
    if not s:
        return set()
    return {int(v) for v in s.replace(' ', '').split(',') if v}


def track_info(path):
    """Describe each track: [(number, name, note count, channels, low, high, start s, end s)]."""
    division, tracks, tempos, names = read_midi(path)
    conv = tick_to_seconds(division, tempos)
    info = []
    for ti, events in enumerate(tracks, 1):
        ons = [e for e in events if e[1] == 'on']
        if not ons:
            info.append((ti, names[ti - 1], 0, [], None, None, 0.0, 0.0))
            continue
        info.append((ti, names[ti - 1], len(ons), sorted({e[2] + 1 for e in ons}),
                     min(e[3] for e in ons), max(e[3] for e in ons),
                     conv(ons[0][0]), conv(events[-1][0])))
    return info, 60e6 / tempos[0][1]


def describe_track(t):
    ti, name, count, chans, lo, hi, start, end = t
    if not count:
        return f"track {ti:2}  {name or '(no name)'}: no notes"
    drum = "  (drums, skipped)" if chans == [DRUM_CHANNEL + 1] else ""
    return (f"track {ti:2}  {name or '(no name)'}: {count} notes, channels "
            f"{','.join(map(str, chans))}, {note_name(lo)}-{note_name(hi)}, "
            f"{start:.1f}-{end:.1f} s{drum}")


def list_file(path):
    info, bpm = track_info(path)
    print(f"{os.path.basename(path)}: {len(info)} tracks, starting tempo {bpm:.0f} BPM")
    for t in info:
        print("  " + describe_track(t))


def build_parser():
    ap = argparse.ArgumentParser(description="Play a MIDI file on a 3D printer's X/Y motors.",
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("Common options:")[1])
    ap.add_argument("midi")
    ap.add_argument("-o", "--out")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--kinematics", choices=("corexy", "cartesian"), default="corexy")
    ap.add_argument("--motor", type=float, choices=(1.8, 0.9), default=1.8)
    ap.add_argument("--rotation-distance", type=float, default=40.0)
    ap.add_argument("--spm", type=float)
    ap.add_argument("--center", type=float, nargs=2, default=(125.0, 125.0))
    ap.add_argument("--size", type=float, nargs=2, default=(100.0, 100.0))
    ap.add_argument("--z", type=float, default=20.0)
    ap.add_argument("--tracks")
    ap.add_argument("--channels")
    ap.add_argument("--melody-tracks")
    ap.add_argument("--transpose", type=int)
    ap.add_argument("--tempo", type=float, default=1.0)
    ap.add_argument("--max-speed", type=float, default=400.0)
    ap.add_argument("--min-freq", type=float, default=80.0)
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--no-home", action="store_true")
    ap.add_argument("--seconds", type=float)
    return ap


def prepare(args):
    """Read the MIDI file and return (pieces, transpose, notes folded) ready to play."""
    if not args.spm:
        args.spm = (360.0 / args.motor) / args.rotation_distance
    notes = collect_notes(args.midi, args)
    pieces = two_voices(notes, bool(parse_list(args.melody_tracks)))
    t0 = pieces[0][0]
    for p in pieces:                            # start the music right away
        p[0] -= t0
        p[1] -= t0
    shift, folded = fit_pitch(pieces, args)
    return pieces, shift, folded


def render_wav(pieces, path, seconds=60.0, rate=22050):
    """Write a rough preview of the two voices as square waves, like the motors sound."""
    import array
    import wave
    end = min(pieces[-1][1], seconds)
    buf = array.array('h', bytes(2 * int(end * rate)))
    for a, b, top, bottom, _, _ in pieces:
        if a >= end:
            break
        i0, i1 = int(a * rate), min(int(b * rate), len(buf))
        for n in (top, bottom):
            if n is None:
                continue
            half = rate / note_freq(n) / 2
            for i in range(i0, max(i0, i1 - int(rate * 0.008))):
                buf[i] += 5000 if int((i - i0) / half) % 2 else -5000
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(buf.tobytes())


def convert(args):
    """Write the G-code file for args (as build_parser makes them); return a one-line summary."""
    pieces, shift, folded = prepare(args)
    lines, secs = motor_moves(pieces, args)

    name = os.path.splitext(os.path.basename(args.midi))[0]
    out_path = args.out or os.path.splitext(args.midi)[0] + ".gcode"
    cx, cy = args.center
    motors = "A and B belt motors" if args.kinematics == 'corexy' else "X and Y motors"
    head = [f"; {name}, played by the {motors}. Made with MotorMIDI.",
            f"; {args.kinematics}, {args.spm:g} full steps per mm, plays within "
            f"{args.size[0]:g} x {args.size[1]:g} mm around X{cx:g} Y{cy:g} at Z{args.z:g}.",
            f"; {secs:.0f} s, transposed {shift:+d} semitones.",
            "; Clear the bed and watch it while it plays."]
    if not args.no_home:
        head.append("G28")
    head += [l for l in args.start.split("\\n") if l.strip()]
    head += ["SAVE_GCODE_STATE NAME=motor_music", "G90", "M220 S100",
             f"G1 Z{args.z:g} F600", f"G1 X{cx:g} Y{cy:g} F6000", "M400"]
    tail = ["M400", f"G1 X{cx:g} Y{cy:g} F6000", "M400",
            "RESTORE_GCODE_STATE NAME=motor_music MOVE=0"]
    tail += [l for l in args.end.split("\\n") if l.strip()]
    with open(out_path, "w") as f:
        f.write("\n".join(head + lines + tail) + "\n")
    speeds = [float(l.split('F')[1]) / 60 for l in lines if l.startswith('G1')]
    return (f"Wrote {out_path}: {secs:.1f} s of music, {len(lines)} lines, "
          f"transposed {shift:+d} semitones, {folded} notes moved an octave to fit, "
          f"toolhead speed up to {max(speeds) if speeds else 0:.0f} mm/s.")


def main():
    args = build_parser().parse_args()
    try:
        if args.list:
            list_file(args.midi)
        else:
            print(convert(args))
    except MidiError as e:
        sys.exit(str(e))
    except (OSError, IndexError, struct.error) as e:
        sys.exit(f"Could not read {args.midi}: {e}")


if __name__ == "__main__":
    main()
