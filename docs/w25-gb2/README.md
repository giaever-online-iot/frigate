# W-25 GB2: laptop evidence scripts (spec rev 8, D23-D25, and rev 9, D26-D28; docs/w25-findings.md "GB2.")

Evidence only: none of this is test tooling or ships. Run with the W-23 venv's python (`bash tests/ezviz/venv.sh`),
`-I`, from a directory holding these files, and with `/snap/bin` first on `PATH`.

- `shapes.py`: the candidate audio RTP timestamp shapes (`1024`, `tick10`, `alt40`, `pair`, `90k`, `8k`).
- `replay_probe.py <repo>`: GB2 a. The shapes through `tests/ezviz/probe.py`'s `AudioDiag`, unchanged.
- `sim_track.py`, `sim_stall.py [proto] [nostall]`: GB2 b. The shapes through `ezviz_source.audio.AudioTrack` with
  an injected clock, with and without 0.5-s holds. `proto` swaps in `proto.py`'s clock.
- `proto.py`: D23's rule as a subclass of `AudioClock` (a prototype; the plan writes the real one test-first).
- `patch_proto.py`: the same rule as an in-place patch of `audio.py`, for the end-to-end runs.
- `fakecam-cam2.diff`: the scratch patches of the fake camera (`W25_CAM2_TS`, `W25_CAM2_STALL`) and of S2 (`W25_S2_T`). Neither is committed to
  `tests/ezviz/fakecam.py` or `serve-ezviz-audio.test.sh`, both of which W-34 is changing.
- `e2e.sh shape:clock:rule[:stall] ...`: GB2 c. S1 and S2 of `serve-ezviz-audio.test.sh` via `W25_ONLY`, in a
  detached tree at c21b3db with the patches above, plus `-t "${W25_S2_T:-12}"` on S2's fresh consumer. It names this
  session's scratch paths; change `S=` and the `cd` to rerun it elsewhere.
- `clicks.py V.txt A.txt`: every white frame and its nearest click from the S2 consumers' metadata files.

Revision 9 (GB2 d):
- `proto9.py`: D26 (the 1-s start window, least-late anchor, drop instead of snap) and D27's counters on top of D23,
  as a subclass of the built `AudioTrack` (a prototype; the plan writes the real one test-first). `EST="two"` is
  D26's estimate, `EST="audio"` A6's suggested direction.
- `sim9.py <repo>/spike/ezviz [scenarios]`: the built track, the built track with D23 (`proto.py`), and `proto9.py`
  with 0.5-, 1- and 2-s windows, over a late first audio frame (`alate:L`), a late first picture (`vlate:L`), 40 ms of
  arrival jitter (`jit:0.040`), the 0.5-s hold (`stall`), a 2-s audio gap (`gap`) and one lost frame (`lost`), in
  both modes. Output: `sim9.out`.
- `patch_proto9.py proto9.py`: appends `proto9.py` to `audio.py` in a throwaway tree and makes it the helper's
  `AudioTrack`; its `counters()` also prints one `proto9-counters` line to stderr (the go2rtc log at debug).
- `rv8-run.diff`: A6's scratch patches (from `review/w25-spec8` 51e51bc, unchanged): `fakecam-cam2.diff`'s options
  plus `RV8_FIRST_LATE` (the fake holds the audio due before `t0 + late` and then sends it in order),
  `AUDIO_BITRATE = 64000`, and D23 in `audio.py`. The rev 9 runs apply it **without** its `audio.py` hunks.
- `e2e9.sh shape:clock:late:stall:scenarios ...`: GB2 d's end-to-end runs in `.worktrees/w25-rv9` (detached at
  38b10ce, the same helper as c21b3db). Output: `run9.out`.
