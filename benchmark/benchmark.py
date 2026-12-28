"""Build and compare rounded-overflow baseline/final APKs on a physical API 29 phone.

Python standard library only. Run --help or --self-test without a connected device.
"""

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

PACKAGE = 'com.nitroimg'
PREFIX = 'packages/react-native/ReactAndroid/src/main/java/com/facebook/react/'
SOURCES = [PREFIX + name for name in (
    'views/view/ReactViewGroup.kt',
    'uimanager/BackgroundStyleApplicator.kt',
    'uimanager/drawable/OutsetBoxShadowDrawable.kt',
)]


def run(args, cwd=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"Command failed: {args}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def gradle_command(android_dir, arguments):
    # On Windows, subprocess does not use cwd to locate an executable.
    # Passing just "gradlew.bat" fails when launched from this script's directory.
    wrapper = (android_dir / ('gradlew.bat' if os.name == 'nt' else 'gradlew')).resolve()
    if not wrapper.is_file():
        raise RuntimeError(f'Gradle wrapper not found: {wrapper}')
    return [str(wrapper), *arguments]


def parse_stats(text):
    # dumpsys prints aggregate and per-window summaries; use the first aggregate only.
    patterns = {
        'frames': r'Total frames rendered:\s*(\d+)',
        'janky_percent': r'Janky frames:\s*\d+\s*\(([\d.]+)%\)',
        'p50': r'50th percentile:\s*(\d+)ms',
        'p90': r'90th percentile:\s*(\d+)ms',
        'p99': r'99th percentile:\s*(\d+)ms',
    }
    values = {}
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if not match:
            raise RuntimeError(f'gfxinfo is missing {key}; inspect the saved raw output.')
        values[key] = float(match[1]) if key == 'janky_percent' else int(match[1])
    if values['frames'] < 60 or not (0 < values['p50'] <= values['p90'] <= values['p99']):
        raise RuntimeError('Insufficient frames or invalid percentiles; refusing a misleading result.')
    return values


def report(rows):
    medians = {label: {key: statistics.median(row[key] for row in rows[label])
                       for key in ('p50', 'p90', 'p99', 'janky_percent')}
               for label in ('baseline', 'final')}
    lines = ['| Median across trials | Baseline | Final patch |',
             '|---|---:|---:|']
    for key, title in [('p50', 'Typical frame time, p50'), ('p90', 'p90'), ('p99', 'p99')]:
        lines.append(f"| {title} | {medians['baseline'][key]:g} ms | {medians['final'][key]:g} ms |")
    change = 100 * (medians['final']['p50'] / medians['baseline']['p50'] - 1)
    lines += ['', f'Median p50 change: {change:+.1f}%. Lower frame times are better.',
              f"Median janky frames: baseline {medians['baseline']['janky_percent']:g}%; "
              f"final {medians['final']['janky_percent']:g}%."]
    if max(value['janky_percent'] for value in medians.values()) >= 95:
        lines += ['Jank is saturated: compare frame times; a similar jank percentage does not prove low overhead.']
    lines += ['These are sequential debug-build measurements on this phone, not a statistical significance test.']
    return '\n'.join(lines), medians


def self_test():
    text = ('Total frames rendered: 500\nJanky frames: 25 (5.00%)\n'
            '50th percentile: 10ms\n90th percentile: 15ms\n99th percentile: 20ms\n')
    assert parse_stats(text + text.replace('10ms', '99ms'))['p50'] == 10
    try:
        parse_stats(text.replace('500', '0'))
        raise AssertionError('Empty trial accepted')
    except RuntimeError:
        pass
    rows = {'baseline': [parse_stats(text)] * 3, 'final': [parse_stats(text)] * 3}
    table, _ = report(rows)
    assert '| Typical frame time, p50 | 10 ms | 10 ms |' in table
    with tempfile.TemporaryDirectory(prefix='rounded benchmark ') as temporary:
        android = Path(temporary) / 'app with spaces' / 'android'
        android.mkdir(parents=True)
        wrapper = android / ('gradlew.bat' if os.name == 'nt' else 'gradlew')
        wrapper.write_text('@echo off\necho wrapper-ok\n' if os.name == 'nt'
                           else '#!/bin/sh\necho wrapper-ok\n')
        if os.name != 'nt':
            wrapper.chmod(0o755)
        command = gradle_command(android, [])
        assert Path(command[0]).is_absolute()
        assert 'wrapper-ok' in run(command, cwd=android)
    print('Passed: aggregate selection, empty-trial rejection, median table, and wrapper launch from a path with spaces.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=Path('D:/nitroimg'))
    parser.add_argument('--rn-root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--serial', help='Physical device serial from adb devices')
    parser.add_argument('--baseline-ref', default='487484e8c8')
    parser.add_argument('--baseline-apk', type=Path)
    parser.add_argument('--final-apk', type=Path)
    parser.add_argument('--trials', type=int, default=3)
    parser.add_argument('--cycles', '--swipes', dest='cycles', type=int, default=12,
                        help='Seconds of in-app automatic scrolling per trial (--swipes is a legacy alias)')
    parser.add_argument('--cooldown', type=float, default=15)
    parser.add_argument('--port', type=int, default=8084)
    parser.add_argument('--offline', action='store_true', help='Use cached Gradle dependencies only')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if args.trials < 3 or args.cycles < 4 or args.cooldown < 0:
        parser.error('Use at least 3 trials, 4 scrolling cycles, and a nonnegative cooldown.')
    if bool(args.baseline_apk) != bool(args.final_apk):
        parser.error('Supply both APK arguments or neither (build both automatically).')
    app, rn = args.app.resolve(), args.rn_root.resolve()
    if not (app / 'App.tsx').is_file():
        parser.error(f'App.tsx not found in {app}')
    checkout_path = str(rn).replace('\\', '/')
    for config in ('android/settings.gradle', 'metro.config.js'):
        content = (app / config).read_text().replace('\\', '/')
        if checkout_path not in content:
            parser.error(f'{config} does not reference {checkout_path}. Configure native and JS source linking first.')
    devices = [line.split()[0] for line in run(['adb', 'devices']).splitlines()[1:]
               if re.search(r'\sdevice$', line.strip()) and not line.startswith('emulator-')]
    serial = args.serial
    if serial is None:
        if len(devices) != 1:
            parser.error('Connect one unlocked physical phone or specify --serial. Devices: ' + str(devices))
        serial = devices[0]
    if serial.startswith('emulator-') or serial not in devices:
        parser.error('The selected serial must be a connected physical device in device state.')

    def adb(*values):
        return run(['adb', '-s', serial, *values])

    sdk = adb('shell', 'getprop', 'ro.build.version.sdk').strip()
    if sdk != '29':
        parser.error(f'This workaround applies only to Android 10/API 29; selected phone is API {sdk}.')
    abi = adb('shell', 'getprop', 'ro.product.cpu.abi').strip()
    if abi not in ('arm64-v8a', 'armeabi-v7a', 'x86', 'x86_64'):
        parser.error(f'Unsupported device ABI: {abi}')
    output = (args.output or app / '.inspection' / ('physical-rounded-' + datetime.now().strftime('%Y%m%d-%H%M%S'))).resolve()
    output.mkdir(parents=True, exist_ok=False)
    print(f'Device {serial}, API {sdk}, ABI {abi}. Keep it unlocked, portrait, and do not interact.')
    metadata = {'serial': serial, 'sdk': sdk, 'abi': abi, 'density': adb('shell', 'wm', 'density'),
                'size': adb('shell', 'wm', 'size'), 'baseline_ref': args.baseline_ref,
                'checkout': run(['git', 'rev-parse', 'HEAD'], cwd=rn).strip(), 'trials': args.trials}
    metadata.update({'scroll_method': 'in-app scrollTo(animated=true), alternating each second',
                     'cycles_per_trial': args.cycles})
    apks = {}
    if args.baseline_apk:
        apks = {'baseline': args.baseline_apk.resolve(), 'final': args.final_apk.resolve()}
    else:
        # Save exact local changes. Only these three production files are temporarily replaced.
        originals = {name: (rn / name).read_bytes() for name in SOURCES}
        baseline = {name: subprocess.check_output(['git', 'show', f'{args.baseline_ref}:{name}'], cwd=rn)
                    for name in SOURCES}
        if originals == baseline:
            raise RuntimeError('Baseline and final source files are identical; no workaround to compare.')
        for name, data in originals.items():
            backup = output / 'source-backup' / name
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(data)

        def build(label):
            print(f'Building {label} for {abi} (log in {output})...', flush=True)
            command = gradle_command(app / 'android', [
                ':app:assembleDebug', f'-PreactNativeArchitectures={abi}', '--console=plain',
            ])
            if args.offline:
                command.append('--offline')
            with (output / f'{label}-build.log').open('w') as log:
                result = subprocess.run(command, cwd=app / 'android', stdout=log, stderr=subprocess.STDOUT)
            if result.returncode:
                raise RuntimeError(f'{label} build failed; see {label}-build.log')
            target = output / f'{label}.apk'
            shutil.copy2(app / 'android/app/build/outputs/apk/debug/app-debug.apk', target)
            apks[label] = target

        build('final')
        try:
            for name, data in baseline.items():
                (rn / name).write_bytes(data)
            build('baseline')
        finally:
            conflicts = []
            for name, data in originals.items():
                current = (rn / name).read_bytes()
                if current not in (data, baseline[name]):
                    conflicts.append(name)
                else:
                    (rn / name).write_bytes(data)
            if conflicts:
                raise RuntimeError('Concurrent source edits detected. Recovery backups: ' + str(output / 'source-backup'))
    for label, apk in apks.items():
        if not apk.is_file():
            raise RuntimeError(f'Missing APK: {apk}')
    metadata['apk_sha256'] = {label: hashlib.sha256(apk.read_bytes()).hexdigest() for label, apk in apks.items()}
    if len(set(metadata['apk_sha256'].values())) != 2:
        raise RuntimeError('The APKs are identical; refusing to compare.')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', args.port))  # Refuse to reuse an unrelated Metro server.
    original_app = (app / 'App.tsx').read_bytes()
    (output / 'App.before.tsx').write_bytes(original_app)
    scene = app / '.inspection' / 'physical-rounded-scene.js'
    scene.parent.mkdir(exist_ok=True)
    shutil.copy2(Path(__file__).with_name('scene.js'), scene)
    entry = b"export {default} from './.inspection/physical-rounded-scene';\n"
    metro_log = (output / 'metro.log').open('w')
    metro = subprocess.Popen(['node', str(app / 'node_modules/@react-native-community/cli/build/bin.js'),
                              'start', '--port', str(args.port)], cwd=app,
                             stdout=metro_log, stderr=subprocess.STDOUT,
                             creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    url = f'http://localhost:{args.port}/index.bundle?platform=android&dev=true&minify=false'
    rows = {'baseline': [], 'final': []}
    success = False
    try:
        (app / 'App.tsx').write_bytes(entry)
        for attempt in range(60):
            try:
                urllib.request.urlopen(url, timeout=30).read()
                break
            except Exception:
                if metro.poll() is not None or attempt == 59:
                    raise RuntimeError('Metro failed to serve benchmark; inspect metro.log.')
                time.sleep(1)
        adb('reverse', f'tcp:{args.port}', f'tcp:{args.port}')
        for trial in range(args.trials):
            # Alternate order to reduce consistent first/second-build bias.
            order = ('baseline', 'final') if trial % 2 == 0 else ('final', 'baseline')
            for label in order:
                print(f'Trial {trial + 1}/{args.trials}: {label}; cooling {args.cooldown:g}s...', flush=True)
                adb('install', '-r', '-t', str(apks[label]))
                adb('shell', 'am', 'force-stop', PACKAGE)
                pref = output / 'devsettings.xml'
                pref.write_text(f'<map><string name="debug_http_host">localhost:{args.port}</string></map>')
                adb('push', str(pref), '/data/local/tmp/rounded-benchmark-devsettings.xml')
                adb('shell', 'run-as', PACKAGE, 'mkdir', '-p', 'shared_prefs')
                adb('shell', 'run-as', PACKAGE, 'cp', '/data/local/tmp/rounded-benchmark-devsettings.xml',
                    f'shared_prefs/{PACKAGE}_preferences.xml')
                time.sleep(args.cooldown)
                adb('shell', 'am', 'start', '-W', '-n', PACKAGE + '/.MainActivity')
                pid = adb('shell', 'pidof', PACKAGE).strip()
                for attempt in range(30):
                    logs = adb('logcat', '-d', '--pid=' + pid, '-s', 'ReactNativeJS')
                    if 'ROUNDED_BENCH_READY' in logs and 'ROUNDED_BENCH_SCROLL_READY' in logs:
                        break
                    time.sleep(1)
                else:
                    (output / f'{label}-{trial}-startup.log').write_text(logs)
                    raise RuntimeError('Benchmark did not mount and scroll; refusing to measure an error or static screen.')
                time.sleep(5)
                before = adb('shell', 'dumpsys', 'battery')
                adb('shell', 'dumpsys', 'gfxinfo', PACKAGE, 'reset')
                started = time.monotonic()
                for _ in range(args.cycles):
                    time.sleep(1)  # The benchmark app scrolls itself; no INJECT_EVENTS permission.
                raw = adb('shell', 'dumpsys', 'gfxinfo', PACKAGE, 'framestats')
                (output / f'{label}-{trial}-framestats.txt').write_text(raw)
                (output / f'{label}-{trial}-battery.txt').write_text(before + '\nAFTER\n' + adb('shell', 'dumpsys', 'battery'))
                values = parse_stats(raw)
                values['measurement_seconds'] = round(time.monotonic() - started, 3)
                rows[label].append(values)
                print(f"  p50/p90/p99: {values['p50']}/{values['p90']}/{values['p99']} ms; "
                      f"janky {values['janky_percent']}%; {values['frames']} frames", flush=True)
                (output / 'partial-results.json').write_text(json.dumps(rows, indent=2))
        table, medians = report(rows)
        (output / 'results.json').write_text(json.dumps({'device': metadata, 'trials': rows, 'medians': medians}, indent=2))
        (output / 'results.md').write_text(table + '\n')
        print('\n' + table + '\n\nSaved results: ' + str(output), flush=True)
        success = True
    finally:
        if (app / 'App.tsx').read_bytes() == entry:
            (app / 'App.tsx').write_bytes(original_app)
        else:
            print('App.tsx changed during measurement; restore manually from ' + str(output / 'App.before.tsx'))
        # Leave the final runtime installed, even when a measurement fails.
        try:
            adb('install', '-r', '-t', str(apks['final']))
            if success:
                urllib.request.urlopen(url, timeout=30).read()
                adb('shell', 'am', 'force-stop', PACKAGE)
                adb('shell', 'am', 'start', '-W', '-n', PACKAGE + '/.MainActivity')
        finally:
            if not success:
                metro.terminate()
            metro_log.close()
        if success:
            print(f'Metro remains running on port {args.port} (PID {metro.pid}); original app restored.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        sys.exit(1)
