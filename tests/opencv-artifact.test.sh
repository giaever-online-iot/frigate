#!/usr/bin/env bash
# Hermetic test for tests/opencv-artifact.sh: fixture roots plus a stub readelf.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1; fail=0; T=$(mktemp -d); trap 'chmod -R u+rwx "$T" 2>/dev/null; rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1"; printf '%s\n' "want: $2" "got:  $3"; fail=1; fi; }
SPREL=usr/lib/python3.11/site-packages
GOOD_RPATH=' 0x000000000000000f (RPATH)              Library rpath: [$ORIGIN/../opencv_contrib_python.libs]'
NEEDED_FF=' 0x0000000000000001 (NEEDED)             Shared library: [libavcodec-76c43bf0.so.59.37.100]'
NEEDED_BL=' 0x0000000000000001 (NEEDED)             Shared library: [libopenblas-r0-f650aae0.3.3.so]'
NEEDED_C=' 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]'
# stub readelf: prints the file named by STUB_OUT, exits STUB_RC (default 0)
cat > "$T/readelf" <<'STUB'
#!/usr/bin/env bash
cat "$STUB_OUT"
exit "${STUB_RC:-0}"
STUB
chmod +x "$T/readelf"
stubout() { printf '%s\n' "$@" > "$T/stub.out"; }
stubdefault() { stubout "$GOOD_RPATH" "$NEEDED_FF" "$NEEDED_BL" "$NEEDED_C"; }
mkroot() { # mkroot <dir>: clean fixture root
  local sp=$1/$SPREL
  mkdir -p "$sp/cv2" "$sp/opencv_contrib_python-4.11.0.86.dist-info" "$sp/opencv_contrib_python.libs"
  printf '%s\n' 'opencv_version = "4.11.0.86"' 'contrib = True' 'headless = False' > "$sp/cv2/version.py"
  : > "$sp/cv2/cv2.abi3.so"
  : > "$sp/opencv_contrib_python-4.11.0.86.dist-info/METADATA"
  : > "$sp/opencv_contrib_python.libs/libavcodec-76c43bf0.so.59.37.100"
  : > "$sp/opencv_contrib_python.libs/libopenblas-r0-f650aae0.3.3.so"
}
run() { # run <root-or-arg...>; sets out, rc
  out=$(STUB_OUT="$T/stub.out" OPENCV_ARTIFACT_READELF="$T/readelf" bash tests/opencv-artifact.sh "$@" 2>&1); rc=$?
}
n=0
fresh() { n=$((n+1)); R="$T/r$n"; mkroot "$R"; SP="$R/$SPREL"; stubdefault; }

fresh; run "$R"; check "clean: exit" 0 $rc
case $out in *'opencv-artifact: PASS'*) check "clean: PASS line" y y ;; *) check "clean: PASS line" y n; echo "$out" ;; esac
case $out in *'ok   - needed in contrib libs (2)'*) check "clean: NEEDED count" y y ;; *) check "clean: NEEDED count" y n; echo "$out" ;; esac
case $out in *$'\n       needed libavcodec-76c43bf0.so.59.37.100'*) check "clean: needed name listed" y y ;; *) check "clean: needed name listed" y n; echo "$out" ;; esac
fresh; mkdir "$SP/opencv_python_headless.libs"; run "$R"; check "headless-libs: exit" 1 $rc
case $out in *'FAIL - no headless path'*) check "headless-libs: FAIL line" y y ;; *) check "headless-libs: FAIL line" y n; echo "$out" ;; esac
fresh; mkdir "$SP/opencv_python_headless-4.11.0.86.dist-info"; run "$R"; check "headless-dist-info: exit" 1 $rc
fresh; mkdir "$SP/opencv_python_headless-4.11.0.90.dist-info"; run "$R"; check "headless-other-version: exit" 1 $rc
fresh; ln -s nowhere "$SP/opencv_python_headless.libs"; run "$R"; check "headless-symlink: exit" 1 $rc
fresh; printf '%s\n' 'contrib = False' 'headless = True' > "$SP/cv2/version.py"; run "$R"; check "headless-won: exit" 1 $rc
fresh; rm -rf "$SP/opencv_contrib_python-4.11.0.86.dist-info"; run "$R"; check "no-contrib-dist-info: exit" 1 $rc
fresh; stubout ' 0x000000000000000f (RPATH)              Library rpath: [$ORIGIN/../opencv_python_headless.libs]' "$NEEDED_FF" "$NEEDED_BL"; run "$R"; check "wrong-rpath: exit" 1 $rc
fresh; stubout ' 0x000000000000001d (RUNPATH)            Library runpath: [$ORIGIN/../opencv_contrib_python.libs]' "$NEEDED_FF" "$NEEDED_BL"; run "$R"; check "runpath-ok: exit" 0 $rc
fresh; rm "$SP/opencv_contrib_python.libs/libopenblas-r0-f650aae0.3.3.so"; run "$R"; check "nf-openblas: exit" 1 $rc
fresh; stubout "$GOOD_RPATH" "$NEEDED_C"; run "$R"; check "no-hashed-needed: exit" 1 $rc
fresh; STUB_RC=3; export STUB_RC; run "$R"; unset STUB_RC; check "readelf-fails: exit" 2 $rc
mkdir "$T/empty"; run "$T/empty"; check "no-site-packages: exit" 2 $rc
run; check "no-args: exit" 2 $rc
fresh; printf 'garbage\n' > "$T/garbage.snap"; run "$T/garbage.snap"; check "bad-snap-file: exit" 2 $rc
fresh; rm "$SP/cv2/cv2.abi3.so"; run "$R"; check "no-cv2-so: exit" 2 $rc
if command -v mksquashfs >/dev/null 2>&1; then
  fresh; mksquashfs "$R" "$T/x.snap" -noappend -quiet >/dev/null 2>&1; run "$T/x.snap"; check "snap-file: exit" 0 $rc
else echo "SKIP - snap-file: no mksquashfs"; fi
exit "$fail"
