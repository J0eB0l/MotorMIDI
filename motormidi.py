# MotorMIDI
#
# Copyright (C) 2026 J0eB0l
#
# This file may be distributed under the terms of the GNU GPLv3 license.
"""
MotorMIDI: a window for midi2gcode. Pick a MIDI file, set up your printer, preview the sound,
and save G-code that plays the song on the printer's X and Y motors.
"""
import json
import os
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import midi2gcode as m2g

APP = "MotorMIDI"
SETTINGS = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "motormidi.json")
DEFAULTS = {
    "kinematics": "corexy", "step_angle": "1.8", "rotation_distance": "40",
    "center_x": "125", "center_y": "125", "size_w": "100", "size_d": "100", "z": "20",
    "home": True, "auto_transpose": True, "transpose": "0", "tempo": "1.0", "seconds": "",
    "max_speed": "400", "start": "", "end": "", "last_dir": "",
}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.minsize(640, 560)
        self.settings = dict(DEFAULTS)
        try:
            with open(SETTINGS) as f:
                self.settings.update(json.load(f))
        except (OSError, ValueError):
            pass
        self.midi_path = tk.StringVar()
        self.vars = {}
        self.track_rows = []
        self.preview_file = os.path.join(tempfile.gettempdir(), "motormidi_preview.wav")
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._close)

    # ------------------------------------------------------------ layout
    def _var(self, key, kind=tk.StringVar):
        v = kind(value=self.settings[key])
        self.vars[key] = v
        return v

    def _build(self):
        pad = {"padx": 6, "pady": 3}
        top = ttk.Frame(self, padding=8)
        top.pack(fill="both", expand=True)

        f = ttk.LabelFrame(top, text="Song", padding=6)
        f.pack(fill="x")
        ttk.Entry(f, textvariable=self.midi_path).pack(side="left", fill="x", expand=True, **pad)
        ttk.Button(f, text="Open MIDI...", command=self._open).pack(side="left", **pad)

        f = ttk.LabelFrame(top, text="Tracks (top note plays on one motor, bottom note on the other)",
                           padding=6)
        f.pack(fill="both", expand=True, pady=6)
        canvas = tk.Canvas(f, height=140, highlightthickness=0)
        sb = ttk.Scrollbar(f, orient="vertical", command=canvas.yview)
        self.tracks_frame = ttk.Frame(canvas)
        self.tracks_frame.bind("<Configure>",
                               lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.tracks_frame, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        ttk.Label(self.tracks_frame, text="Open a MIDI file to see its tracks.").grid(sticky="w")

        f = ttk.LabelFrame(top, text="Printer", padding=6)
        f.pack(fill="x")
        ttk.Label(f, text="Kinematics").grid(row=0, column=0, sticky="w", **pad)
        ttk.Combobox(f, textvariable=self._var("kinematics"), values=("corexy", "cartesian"),
                     state="readonly", width=10).grid(row=0, column=1, sticky="w", **pad)
        ttk.Label(f, text="Motors").grid(row=0, column=2, sticky="w", **pad)
        motors = ttk.Frame(f)
        motors.grid(row=0, column=3, sticky="w", **pad)
        angle = self._var("step_angle")
        ttk.Radiobutton(motors, text="1.8\u00b0", value="1.8", variable=angle).pack(side="left")
        ttk.Radiobutton(motors, text="0.9\u00b0", value="0.9", variable=angle).pack(side="left", padx=6)
        ttk.Label(f, text="rotation_distance").grid(row=0, column=4, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("rotation_distance"), width=6).grid(
            row=0, column=5, sticky="w", **pad)
        ttk.Label(f, text="Play around X / Y").grid(row=1, column=0, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("center_x"), width=7).grid(row=1, column=1, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("center_y"), width=7).grid(row=1, column=2, sticky="w", **pad)
        ttk.Label(f, text="Box size W x D").grid(row=1, column=3, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("size_w"), width=6).grid(row=1, column=4, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("size_d"), width=6).grid(row=1, column=5, sticky="w", **pad)
        ttk.Label(f, text="Z height").grid(row=2, column=0, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("z"), width=7).grid(row=2, column=1, sticky="w", **pad)
        ttk.Label(f, text="Max motor speed mm/s").grid(row=2, column=2, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("max_speed"), width=6).grid(row=2, column=3, sticky="w", **pad)
        ttk.Checkbutton(f, text="Home first (G28)", variable=self._var("home", tk.BooleanVar)).grid(
            row=2, column=4, columnspan=2, sticky="w", **pad)

        f = ttk.LabelFrame(top, text="Music", padding=6)
        f.pack(fill="x", pady=6)
        ttk.Checkbutton(f, text="Pick the octave for me",
                        variable=self._var("auto_transpose", tk.BooleanVar)).grid(
            row=0, column=0, sticky="w", **pad)
        ttk.Label(f, text="or transpose semitones").grid(row=0, column=1, sticky="w", **pad)
        ttk.Spinbox(f, from_=-36, to=36, textvariable=self._var("transpose"), width=5).grid(
            row=0, column=2, sticky="w", **pad)
        ttk.Label(f, text="Tempo x").grid(row=0, column=3, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("tempo"), width=5).grid(row=0, column=4, sticky="w", **pad)
        ttk.Label(f, text="Stop after s").grid(row=0, column=5, sticky="w", **pad)
        ttk.Entry(f, textvariable=self._var("seconds"), width=6).grid(row=0, column=6, sticky="w", **pad)

        f = ttk.LabelFrame(top, text="Extra G-code (for example, turn quiet stepping off and back on)",
                           padding=6)
        f.pack(fill="x")
        ttk.Label(f, text="Before the song").grid(row=0, column=0, sticky="nw", **pad)
        self.start_text = tk.Text(f, height=2, width=60)
        self.start_text.grid(row=0, column=1, sticky="ew", **pad)
        self.start_text.insert("1.0", self.settings["start"])
        ttk.Label(f, text="After the song").grid(row=1, column=0, sticky="nw", **pad)
        self.end_text = tk.Text(f, height=2, width=60)
        self.end_text.grid(row=1, column=1, sticky="ew", **pad)
        self.end_text.insert("1.0", self.settings["end"])
        f.columnconfigure(1, weight=1)

        f = ttk.Frame(top)
        f.pack(fill="x", pady=8)
        self.preview_btn = ttk.Button(f, text="Preview sound", command=self._preview)
        self.preview_btn.pack(side="left", **pad)
        ttk.Button(f, text="Stop", command=self._stop).pack(side="left", **pad)
        ttk.Button(f, text="Save G-code...", command=self._save).pack(side="right", **pad)
        self.status = tk.StringVar(value="Pick a MIDI file (.mid). Audio files like mp3 will not work.")
        ttk.Label(top, textvariable=self.status, wraplength=600, foreground="#444").pack(fill="x")

    # ------------------------------------------------------------ tracks
    def _open(self):
        path = filedialog.askopenfilename(
            title="Open a MIDI file", initialdir=self.settings.get("last_dir") or None,
            filetypes=[("MIDI files", "*.mid *.midi *.rmi"), ("All files", "*.*")])
        if path:
            self._load(path)

    def _load(self, path):
        try:
            info, bpm = m2g.track_info(path)
        except (m2g.MidiError, OSError, IndexError, ValueError) as e:
            messagebox.showerror(APP, f"Could not open that file.\n\n{e}")
            return
        self.midi_path.set(path)
        self.settings["last_dir"] = os.path.dirname(path)
        for w in self.tracks_frame.winfo_children():
            w.destroy()
        self.track_rows = []
        ttk.Label(self.tracks_frame, text="Use").grid(row=0, column=0)
        ttk.Label(self.tracks_frame, text="Melody").grid(row=0, column=1)
        ttk.Label(self.tracks_frame, text=f"{bpm:.0f} BPM to start").grid(row=0, column=2, sticky="w")
        row = 1
        for t in info:
            ti, name, count, chans, *_ = t
            if not count:
                continue
            drums = chans == [m2g.DRUM_CHANNEL + 1]
            use = tk.BooleanVar(value=not drums)
            mel = tk.BooleanVar(value=False)
            cb = ttk.Checkbutton(self.tracks_frame, variable=use)
            cb.grid(row=row, column=0)
            mb = ttk.Checkbutton(self.tracks_frame, variable=mel)
            mb.grid(row=row, column=1)
            if drums:
                cb.state(["disabled"])
                mb.state(["disabled"])
            ttk.Label(self.tracks_frame, text=m2g.describe_track(t)).grid(
                row=row, column=2, sticky="w", padx=4)
            self.track_rows.append((ti, use, mel))
            row += 1
        self.status.set(f"{os.path.basename(path)}: {len(self.track_rows)} tracks with notes. "
                        "Tick Melody on a track to take the top voice only from it.")

    # ------------------------------------------------------------ converting
    def _args(self, out=None):
        if not self.midi_path.get():
            raise m2g.MidiError("Open a MIDI file first.")
        v = {k: var.get() for k, var in self.vars.items()}
        try:
            spm = (360.0 / float(v["step_angle"])) / float(v["rotation_distance"])
            argv = [self.midi_path.get(), "--kinematics", v["kinematics"], "--spm", f"{spm:g}",
                    "--center", str(float(v["center_x"])), str(float(v["center_y"])),
                    "--size", str(float(v["size_w"])), str(float(v["size_d"])),
                    "--z", str(float(v["z"])), "--tempo", str(float(v["tempo"])),
                    "--max-speed", str(float(v["max_speed"]))]
            if not v["auto_transpose"]:
                argv += ["--transpose", str(int(float(v["transpose"])))]
            if str(v["seconds"]).strip():
                argv += ["--seconds", str(float(v["seconds"]))]
        except (ValueError, ZeroDivisionError):
            raise m2g.MidiError("One of the number boxes has something that is not a number.")
        used = [str(ti) for ti, use, _ in self.track_rows if use.get()]
        melody = [str(ti) for ti, use, mel in self.track_rows if use.get() and mel.get()]
        if self.track_rows and not used:
            raise m2g.MidiError("Tick at least one track to use.")
        if used:
            argv += ["--tracks", ",".join(used)]
        if melody:
            argv += ["--melody-tracks", ",".join(melody)]
        if not v["home"]:
            argv.append("--no-home")
        if out:
            argv += ["-o", out]
        args = m2g.build_parser().parse_args(argv)
        args.start = self.start_text.get("1.0", "end").strip().replace("\n", "\\n")
        args.end = self.end_text.get("1.0", "end").strip().replace("\n", "\\n")
        return args

    def _save(self):
        try:
            self._args()
        except m2g.MidiError as e:
            messagebox.showwarning(APP, str(e))
            return
        base = os.path.splitext(os.path.basename(self.midi_path.get()))[0]
        out = filedialog.asksaveasfilename(
            title="Save G-code", defaultextension=".gcode", initialfile=base + ".gcode",
            initialdir=os.path.dirname(self.midi_path.get()),
            filetypes=[("G-code", "*.gcode"), ("All files", "*.*")])
        if not out:
            return
        try:
            msg = m2g.convert(self._args(out))
        except (m2g.MidiError, OSError, IndexError, ValueError) as e:
            messagebox.showerror(APP, str(e))
            return
        self.status.set(msg + " Clear the bed and watch the printer while it plays.")

    def _preview(self):
        try:
            args = self._args()
        except m2g.MidiError as e:
            messagebox.showwarning(APP, str(e))
            return
        self.preview_btn.state(["disabled"])
        self.status.set("Making the preview...")

        def work():
            try:
                pieces, shift, folded = m2g.prepare(args)
                m2g.render_wav(pieces, self.preview_file, seconds=args.seconds or 60.0)
                self.after(0, self._play, shift)
            except Exception as e:                  # shown to the user, not raised in a thread
                self.after(0, self._preview_failed, str(e))
        threading.Thread(target=work, daemon=True).start()

    def _preview_failed(self, msg):
        self.preview_btn.state(["!disabled"])
        messagebox.showerror(APP, msg)

    def _play(self, shift):
        self.preview_btn.state(["!disabled"])
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(self.preview_file, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.status.set(f"Playing a preview of up to 60 s (transposed {shift:+d}). "
                            "The printer will sound buzzier.")
        else:
            self.status.set(f"Preview saved as {self.preview_file}.")

    def _stop(self):
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(None, 0)

    def _close(self):
        self._stop()
        for k, var in self.vars.items():
            self.settings[k] = var.get()
        self.settings["start"] = self.start_text.get("1.0", "end").strip()
        self.settings["end"] = self.end_text.get("1.0", "end").strip()
        try:
            with open(SETTINGS, "w") as f:
                json.dump(self.settings, f, indent=1)
        except OSError:
            pass
        self.destroy()


if __name__ == "__main__":
    app = App()
    if len(sys.argv) > 1:                           # a MIDI file dropped on the program
        app.after(100, app._load, sys.argv[1])
    app.mainloop()
