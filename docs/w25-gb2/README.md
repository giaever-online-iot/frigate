# W-25 GB2: laptop evidence scripts (spec rev 8, D23-D25; docs/w25-findings.md "GB2.")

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
