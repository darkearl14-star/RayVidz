"""Show frame/encoding progress or start a video render and watch it locally."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / 'Episode Sources' / 'rainbow-egg'

def read(path):
    try:
        data = path.read_bytes()
        return data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8', errors='replace')
    except OSError:
        return ''

def timestamp(text, label):
    m = re.search(r'^' + re.escape(label) + r':\s*([^;\r\n]+)', text, re.M)
    try:
        return datetime.fromisoformat(m.group(1).strip()) if m else None
    except ValueError:
        return None

def clock(seconds):
    if seconds is None:return '--:--:--'
    s = max(0, int(seconds))
    return f'{s//3600:02}:{s//60%60:02}:{s%60:02}'

def usage(folder):
    try:
        d = json.loads((folder/'token-usage.json').read_text(encoding='utf-8'))
        return f"Tokens: {d['input'] + d['output']:,} ({'estimated' if d['estimated'] else 'reported'}; input {d['input']:,}, output {d['output']:,})"
    except (OSError, ValueError, TypeError, KeyError):
        return 'Tokens: unavailable; record a reported or estimated count separately'

def snapshot(folder, total, seconds):
    status = read(folder/'final-status.txt')
    start, end = timestamp(status, 'Started'), timestamp(status, 'Frame render ended')
    now = datetime.now().astimezone()
    elapsed = max(0, (now-start).total_seconds()) if start else None
    recorded = re.search(r'^Frames rendered:\s*(\d+)', status, re.M)
    recorded_count = int(recorded.group(1)) if recorded else 0
    baseline_match = re.search(r'^Baseline frames:\s*(\d+)', status, re.M)
    baseline = int(baseline_match.group(1)) if baseline_match else 0
    numbers = []
    for frame in (folder/'animated-frames').glob('frame_*.png'):
        if frame.is_file():
            match = re.search(r'(\d+)$', frame.stem)
            if match:
                numbers.append(int(match.group(1)))
    on_disk = max(numbers, default=0)
    count = min(total, max(recorded_count, on_disk))
    matches = re.findall(r'Encoding ended:.*?exit:\s*(-?\d+)', status)
    if matches:
        result = int(matches[-1])
        return ('Complete' if result == 0 else 'Encoding failed', 100 if result == 0 else None, count, elapsed, None, True)
    if end and count < total:return ('Render failed', None, count, elapsed, None, True)
    if end:
        matches = re.findall(r'Encoded seconds\s+(\d+)', read(folder/'finish.log'))
        done = min(seconds, int(matches[-1])) if matches else 0
        encoding_elapsed = max(0, (now-end).total_seconds())
        eta = encoding_elapsed*(seconds-done)/done if done else None
        return ('Encoding video', done/seconds*100, count, elapsed, eta, False)
    newly_rendered = max(0, count - baseline)
    eta = elapsed*(total-count)/newly_rendered if elapsed is not None and newly_rendered else None
    return ('Rendering frames' if start else 'Waiting for render', count/total*100, count, elapsed, eta, False)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--episode', type=Path, default=DEFAULT)
    p.add_argument('--total', type=int, default=1440)
    p.add_argument('--seconds', type=float, default=48)
    p.add_argument('--interval', type=float, default=2)
    p.add_argument('--start', action='store_true', help='Run this episode’s render_worker.ps1 and monitor it')
    p.add_argument('--resume', action='store_true', help='Resume a render when --start is used and numbered frames already exist')
    p.add_argument('--once', action='store_true', help='Print one progress update')
    p.add_argument('--record-tokens', type=int, nargs=2, metavar=('INPUT', 'OUTPUT'), help='Save manually supplied input and output tokens')
    p.add_argument('--estimate', action='store_true', help='Mark supplied token counts as estimates')
    a = p.parse_args(); folder = a.episode.resolve()
    if a.total <= 0 or a.seconds <= 0 or a.interval <= 0:p.error('total, seconds and interval must be positive')
    if a.record_tokens is not None:
        if min(a.record_tokens) < 0:p.error('token counts cannot be negative')
        folder.mkdir(parents=True, exist_ok=True)
        record = {'input': a.record_tokens[0], 'output': a.record_tokens[1], 'estimated': a.estimate, 'source': 'manually entered', 'recorded_at': datetime.now().astimezone().isoformat()}
        (folder/'token-usage.json').write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8')
        print(usage(folder));return 0
    if a.estimate:p.error('--estimate requires --record-tokens')
    if a.resume and not a.start:p.error('--resume requires --start')
    child = None
    if a.start:
        worker = folder/'render_worker.ps1'
        if not worker.is_file():p.error(f'No render_worker.ps1 in {folder}')
        has_frames = any((folder/'animated-frames').glob('frame_*.png'))
        if has_frames and not a.resume:p.error('Existing frames found: use --resume to continue this partial render.')
        if a.resume and not has_frames:p.error('No existing frames found to resume.')
        command = ['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(worker)]
        if a.resume:command.append('-Resume')
        previous_start = timestamp(read(folder/'final-status.txt'), 'Started')
        child = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            new_start = timestamp(read(folder/'final-status.txt'), 'Started')
            if new_start and new_start != previous_start:break
            if child.poll() is not None:
                print(f'Render worker stopped during startup (exit {child.returncode}); check its logs.');return child.returncode or 1
            time.sleep(.2)
    print(f'Video: {folder.name}\n{usage(folder)}', flush=True)
    try:
        while True:
            phase, percent, count, elapsed, eta, done = snapshot(folder, a.total, a.seconds)
            fill = 0 if percent is None else min(25, int(percent/4))
            pct = '--' if percent is None else f'{percent:5.1f}%'
            line = f"{phase}: [{'#'*fill}{'-'*(25-fill)}] {pct} | frames {count}/{a.total} | elapsed {clock(elapsed)} | ETA {clock(eta)}"
            print(('\r' if sys.stdout.isatty() else '')+line, end='' if sys.stdout.isatty() and not (done or a.once) else '\n', flush=True)
            if done or a.once:return 1 if 'failed' in phase else 0
            if child is not None and child.poll() is not None:
                print(f'\nRender worker stopped (exit {child.returncode}); check its logs.');return child.returncode or 1
            time.sleep(a.interval)
    except KeyboardInterrupt:
        print('\nMonitor closed; the render continues in the background.');return 0

if __name__ == '__main__':raise SystemExit(main())
