# React Native phone benchmark harness

This harness benchmarks the RN workaround, not the native-only application in this repository. It requires the previously configured `nitroimg` debug host (package `com.nitroimg`) linked to the React Native source checkout in both Gradle and Metro. It is not a generic CLI for arbitrary RN apps.

Python 3, Node, adb, JDK 17+ and Android SDK/NDK are required. Connect an unlocked physical Android 10/API 29 phone with USB debugging enabled. Keep it in portrait orientation and do not interact during measurement.

From this repository:

```powershell
python benchmark/benchmark.py --rn-root D:/RN_Practice/open_source/react-native --app D:/nitroimg --serial YOUR_PHONE_SERIAL
```

Always pass the actual RN checkout using `--rn-root`; omitting it uses the current directory. The host's settings.gradle and metro.config.js must reference that checkout. The script builds baseline and final APKs for the selected phone ABI. Baseline defaults to `487484e8c8`; final uses the three currently modified production Kotlin files. It backs up and temporarily substitutes those three files to build baseline, restores them in finally, then temporarily mounts the 60-card benchmark in App.tsx.

In-app scrollTo provides alternating native smooth scrolling every second; no INJECT_EVENTS permission is needed. Card transforms use the native animation driver. The script waits for an actual native scroll event before measuring. It alternates build order, runs 3 trials per build, cools down for 15 seconds before each trial and warms animation for five seconds. Use `--trials 5 --cooldown 30 --cycles 20` for longer runs. Avoid source edits or other builds during measurement.

For a previously built APK pair matching this phone:

```powershell
python benchmark/benchmark.py --rn-root D:/RN_Practice/open_source/react-native --app D:/nitroimg --serial YOUR_PHONE_SERIAL --baseline-apk D:/path/baseline.apk --final-apk D:/path/final.apk
```

Results are saved under the host's `.inspection/physical-rounded-TIMESTAMP`: APKs, recovery backups, logs, battery temperatures, raw gfxinfo framestats, individual measurements, results.json and the median table results.md. On success the original app is restored, the patched runtime remains installed, and Metro remains on port 8084 (PID printed). If interrupted during a build the previously installed APK can remain unchanged; source restoration still runs. Stop Metro manually when finished.

The table uses medians of trial percentiles, not percentiles pooled over all frames. These are sequential debug-build samples; they do not establish statistical significance. The visible card count depends on device dimensions. Saturated jank produces a warning. Physical and earlier emulator runs used different scrolling methods, so compare baseline versus final within each experiment.

Checks without a device:

```powershell
python benchmark/benchmark.py --self-test
python benchmark/benchmark.py --help
```
