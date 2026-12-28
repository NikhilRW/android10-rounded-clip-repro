# Physical Android 10 benchmark

This local diagnostic compares unmodified React Native at `487484e8c8` with
the current rounded-overflow workaround. It is not part of the proposed upstream fix.
It uses the already configured `D:\nitroimg` app, linked to this checkout for both
JavaScript and native code. Python 3, Node, adb, Java and the Android build tools
must be available. No additional Python packages are required.

1. Enable USB debugging on a **physical Android 10 / API 29** phone, connect it,
   and accept the USB debugging prompt. Android 9 or 11 will not exercise this
   API-29-only workaround; the script refuses those devices.
2. Keep the phone unlocked and in portrait orientation. Stop other builds and
   avoid interacting with the phone during measurement. Keep charging and power
   conditions consistent. Do not edit the three React Native production files
   or `App.tsx` while this script runs.
3. From the React Native repository root, run:

   ```powershell
   adb devices
   python local-tests/rounded-overflow/benchmark.py --serial YOUR_PHONE_SERIAL
   ```

An emulator can remain connected: the script uses `adb -s YOUR_PHONE_SERIAL`
for every device operation. With exactly one physical phone, `--serial` is optional.

The script builds **both APKs for the phone's CPU architecture**, before measuring.
The existing x86 emulator APKs cannot be installed on an ARM phone. The first
native build can take several minutes and may download dependencies.

For more trials or a longer pause between measurements:

```powershell
python local-tests/rounded-overflow/benchmark.py --serial YOUR_PHONE_SERIAL --trials 5 --cooldown 30
```

The default is 3 trials per build with alternating build order, a 15-second
cooldown before each trial, a five-second animation warmup, and 12 seconds of
alternating in-app smooth scrolling. Sixty bordered rounded cards are mounted and animated using
the native driver. The visible card count depends on the phone's dimensions.
Density is recorded but not changed.

The app calls `ScrollView.scrollTo()` itself. ADB input injection is not used,
so OEM restrictions on `INJECT_EVENTS` do not prevent measurement. The script
checks that a native scroll event actually occurred before starting a trial.
Use `--cycles 20` for a longer measurement. Because this scrolling method differs
from the earlier emulator experiment's injected gestures, compare baseline and
final within this script's new runs rather than comparing absolute numbers to
the old emulator table.

The script temporarily replaces three production files with the baseline
versions **only while building the baseline APK**, restores their exact local
contents in `finally`, and temporarily replaces `nitroimg/App.tsx` with the
benchmark. Recovery copies, APKs, build logs, battery temperatures, raw
`dumpsys gfxinfo framestats`, individual trial results and the final table are
saved under `D:\nitroimg\.inspection\physical-rounded-TIMESTAMP`.
On normal completion the original app code is restored and the final patched
APK is left installed. Metro stays running on port 8084 for the original app;
its PID and log path are printed. If interrupted during a build, source
restoration runs, but the previously installed phone APK may remain unchanged.

Example output (illustrative values, not a phone measurement):

```text
| Median across trials | Baseline | Final patch |
|---|---:|---:|
| Typical frame time, p50 | 23 ms | 24 ms |
| p90 | 25 ms | 26 ms |
| p99 | 30 ms | 31 ms |
```

The table uses the median of each trial's reported percentile, matching our
emulator report. It does not pool all frames into a single percentile. Lower
times are better. A saturated jank percentage triggers a warning. Sequential
debug-build samples do not establish statistical significance or guarantee
production performance; inspect the individual trials and temperature logs.

To reuse an APK pair previously built for this phone, instead of rebuilding:

```powershell
python local-tests/rounded-overflow/benchmark.py --serial YOUR_PHONE_SERIAL --baseline-apk D:/path/baseline.apk --final-apk D:/path/final.apk
```

Both APKs must use package `com.nitroimg`, be debug builds from this experiment,
and match the phone's architecture. The script rejects identical APK hashes.

Local checks that do not need a phone:

```powershell
python local-tests/rounded-overflow/benchmark.py --help
python local-tests/rounded-overflow/benchmark.py --self-test
```
