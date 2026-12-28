# Android 10 rounded Canvas clipping draws covered content above an opaque cover

A small **Android-framework-only** reproduction of React Native [#61237](https://github.com/react/react-native/issues/61237). It contains one Activity and one custom View, with no React Native, AndroidX, or third-party runtime dependency.

Expected: only �Second screen (native Canvas)� on white. On the affected API 29 renderer, the earlier red card and its text remain visible over the later full-surface white rectangle. The source deliberately draws the white cover after the red card and restores the rounded clip before drawing that cover.

Related implementation: [React Native draft PR #61373](https://github.com/react/react-native/pull/61373). It remains a draft because the physical stress benchmark shows a performance regression.

## Build and reproduce

Requirements: JDK 17+, Android SDK platform 37, and an Android 10/API 29 emulator or phone. Gradle 9.4.1 and Android Gradle Plugin 9.2.1 are pinned. Put `sdk.dir=/path/to/Android/Sdk` in untracked `local.properties`, or configure `ANDROID_HOME`.

```powershell
.\gradlew.bat :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell wm density 440
adb shell am start -S -n com.example.roundedclip/.MainActivity --es mode baseline
```

On Linux/macOS use `./gradlew`. With multiple devices use `adb -s SERIAL` for every command. Density changes affect the whole device; `adb shell wm density reset` restores its default. Use a dedicated emulator when possible. The Activity explicitly lays out behind the system bars so the cover fills the drawing surface.

## Native code proving this is not specific to React Native views

The core sequence in [MainActivity.java](app/src/main/java/com/example/roundedclip/MainActivity.java) is:

```java
// Earlier drawing.
canvas.drawRect(0, 0, getWidth(), header, bluePaint);
canvas.drawRoundRect(card, radius, radius, redPaint);

int saved = canvas.save();
canvas.clipPath(roundedPath);
canvas.drawText("First screen", 0, textY, blackPaint);
canvas.restoreToCount(saved);

// Later drawing: it must cover the card, and the rounded clip is already restored.
canvas.drawRect(0, 0, getWidth(), getHeight(), whitePaint);
canvas.drawText("Second screen", 0, secondTextY, blackPaint);
```

The snippet uses descriptive paint names for readability; the executable implementation reuses one Paint. Reproduction without React Native establishes a platform rendering problem that RN's drawing choices can trigger. It does not by itself prove a specific internal Skia instruction is faulty.

## Controlled modes

Launch with `--es mode NAME` using the command above:

| Mode | Change | Expected diagnostic purpose |
|---|---|---|
| `baseline` | Hard rounded clip, 100 dp blue header, opaque full-surface cover | Exposes the failure on the tested renderer |
| `noClip` | Skip `Canvas.clipPath` | Removes the rounded clipping operation |
| `partialCover` | Inset cover by 1 physical pixel | Avoids a full-surface clear |
| `shaderCover` | Use an opaque white-to-nearly-white gradient | Avoids constant-color clear conversion |
| `header92` | Blue header 92 dp tall | About 253 px at 440 dpi, below partial-clear threshold |
| `header94` | Blue header 94 dp tall | About 259 px at 440 dpi, above threshold |
| `layer` | Isolate the complete card with `saveLayer`/`restoreToCount` | Demonstrates the workaround under investigation |

Verified in the standalone app on API 29 x86 at 440 dpi: baseline and pixel-aligned header94 show the red card; noClip, partialCover, shaderCover, header92 and layer show only the covering screen. [Per-mode results](evidence/native-results.json).

![Native failure](evidence/native-baseline.png)

![Native offscreen-layer control](evidence/native-layer.png)

Header coordinates are rounded to physical pixels, matching RN layout. An unrounded 94 dp header is 258.5 px at 440 dpi and avoids the partial-clear conversion because its edge is not pixel-aligned.

Hardware-specific results may vary. API 28/30 are useful controls; this repository does not claim a fix for those platforms.

## Source-level explanation and evidence limits

In Android 10 Skia:

1. [`drawFilledRectAsClear`](https://android.googlesource.com/platform/external/skia/+/android-10.0.0_r1/src/gpu/GrRenderTargetContext.cpp#540) can convert a constant opaque rectangle to a clear. A pixel-aligned partial rectangle must exceed 256 px in both dimensions. A rectangle covering the render target can become a full-screen clear.
2. [`resetForFullscreenClear`](https://android.googlesource.com/platform/external/skia/+/android-10.0.0_r1/src/gpu/GrRenderTargetOpList.cpp#548) retains earlier operations if stencil state must be preserved.
3. [`internalClear`](https://android.googlesource.com/platform/external/skia/+/android-10.0.0_r1/src/gpu/GrRenderTargetContext.cpp#312) can create a full-screen GrClearOp using `SkIRect::MakeEmpty()`.
4. The [`GrClearOp` constructor](https://android.googlesource.com/platform/external/skia/+/android-10.0.0_r1/src/gpu/ops/GrClearOp.h#57) disables its scissor for full-screen execution but records bounds from that empty rectangle.
5. Backward operation combining relies on overlap bounds. The later full-screen clear can appear non-overlapping with intervening card operations, then merge into the earlier blue clear's position because its actual unrestricted clip contains that clear.

This explains the observed combination of rounded clipping, an earlier blue header, a full-surface opaque cover, and density. A 100 dp header is 200 px at 320 dpi but 275 px at 440 dpi. Separate RN-host tests at fixed 440 dpi switched from correct at 92 dp to failing at 94 dp; transparent header, inset cover, and gradient controls also removed the failure.

**Confidence boundary:** the controls and source inspection strongly support this mechanism. We have not instrumented the emulator's GPU operation list or rebuilt Android with a patched Skia. The same constructor exists in Android 11 source, so its presence alone does not establish the complete failing execution path. Do not describe this repository as validating a patched Skia build.

## React Native workaround

Main at `487484e8c8` avoids the original uniform-radius/no-border case via RenderNode outline clipping on API 28�29 (commit `5dc1d78193`). Bordered and mixed-radius cases still use the canvas fallback and reproduced in the standalone RN host.

The experimental RN patch isolates the complete fallback view draw on API 29. It preserves the existing outline route, uses a side-effect-free eligibility query, invalidates on layer-bound changes, and includes the view's own shadows/outlines in layer bounds. An initial version cropped those effects; the corrected version restores them.

[Baseline visual checks](evidence/baseline-visual.png), [intermediate cropping regression](evidence/patched-visual.png), [corrected visual checks](evidence/final-visual.png).

The targeted Robolectric clipping suite passed 22 tests (zero failures/errors/skips), with build/install and Kotlin formatting checks passing. GPU validation on API 29/440 dpi covered bordered/mixed-radius cards, elevation/box shadows, brightness/opacity filters, outlines, nested clips, and eight runtime property states. Static final/baseline comparison differed by no more than 4/255 per color channel. One outline/nested-clip runtime state had small edge-pixel changes. This is targeted validation, not the entire React Native test suite.

## Performance � an unresolved tradeoff

60 mounted bordered rounded cards animate while scrolling. Visible count depends on viewport size. Three debug-build trials per build; table entries are medians across trial percentiles, not pooled-frame percentiles.

### Physical Android 10 phone

API 29, ARM64, 1080�2340, 440 dpi. In-app automatic smooth scrolling; build order alternates. [Saved individual trials and medians](evidence/physical-performance.json).

| Median across trials | Baseline | Final patch |
|---|---:|---:|
| Typical frame time, p50 | 16 ms | 19 ms |
| p90 | 25 ms | 28 ms |
| p99 | 44 ms | 46 ms |
| Janky frames | 15.76% | 33.95% |

The measured p50 increase is 18.75%; jank increases by 18.19 percentage points. This is a meaningful cost in this stress workload, not evidence of a free workaround. Samples are limited and are not a statistical significance test.

### API 29 x86 emulator

1080�2280, 440 dpi; injected scrolling gestures (a different scrolling method from the physical-device run).

| Median across trials | Baseline | Final patch |
|---|---:|---:|
| Typical frame time, p50 | 23 ms | 24 ms |
| p90 | 25 ms | 26 ms |
| p99 | 30 ms | 31 ms |

Both emulator builds were approximately 100% janky, so percentages were saturated. Do not compare the phone and emulator absolute values as the same experiment.

The [benchmark harness](benchmark/README.md) targets the existing main-linked `nitroimg` host, not this native-only APK. Pass `--rn-root /path/to/react-native --app /path/to/nitroimg` when using it outside the original workspace. It builds baseline/final APKs, records raw gfxinfo results, and restores the local source. The native-only app above needs no RN checkout.

The RN workaround should remain under review while performance and alternative approaches are evaluated. No system Skia replacement is supplied here.

## Authorship

This contribution was written by Codex. I, Nikhil (@NikhilRW), take full responsibility for the submitted code and documentation.
