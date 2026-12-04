import argparse
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from configuration import load_json

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'servers.json')

FIRST_SAMPLE_SEC = 1.0

SECTIONS = [
    [('cpu', 'CPU 사용률(%)'), ('mem', '메모리 사용률(%)')],
    [('gpu', 'GPU SM 활성률(%)'), ('gpu_mem', 'GPU 메모리 사용률(%)'), ('gpu_power', 'GPU 전력(W)'), ('gpu_temp', 'GPU 온도(°C)')],
]

ROWS = [row for section in SECTIONS for row in section]

GPU_KEYS = [k for k, _ in SECTIONS[1]]


def load_config(path):
    try:
        cfg = load_json(path)
    except FileNotFoundError:
        sys.exit(f'설정 파일을 찾을 수 없습니다: {path}')
    except (ValueError, OSError) as e:
        sys.exit(f'설정 파일 형식 오류({path}): {e}')
    servers = cfg.get('servers') or []
    if not servers:
        sys.exit(f"{path}: 'servers' 항목이 비어있습니다")
    for server in servers:
        for key in ('name', 'node_exporter'):
            if not server.get(key):
                sys.exit(f"{path}: 서버 설정에 '{key}'가 없습니다")
    return {'timeout': float(cfg.get('timeout_sec', 0.8)), 'servers': servers}


def scrape(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode()


def collect(cfg, state, pool):
    jobs = {}
    for server in cfg['servers']:
        urls = [server['node_exporter']]
        if server.get('accel_type') == 'gpu' and server.get('accel_exporter'):
            urls.append(server['accel_exporter'])
        for url in urls:
            if url not in jobs:
                jobs[url] = pool.submit(scrape, url, cfg['timeout'])
    results = {}
    for url, future in jobs.items():
        try:
            results[url] = future.result()
        except Exception as e:
            results[url] = e
    columns = []
    for i, server in enumerate(cfg['servers']):
        try:
            columns.append((server, *server_usage(server, state[i], results)))
        except Exception as e:
            columns.append((server, e, [e]))
    return columns

LINE = re.compile('^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\\{(.*)\\})?\\s+(\\S+)(?:\\s+\\S+)?$')


def parse(text):
    metrics = {}
    for line in text.splitlines():
        if not line or line[0] == '#':
            continue
        m = LINE.match(line)
        if not m:
            continue
        try:
            v = float(m.group(3))
        except ValueError:
            continue
        if not math.isnan(v):
            metrics.setdefault(m.group(1), []).append((m.group(2) or '', v))
    return metrics


def values(metrics, name):
    return [v for _, v in metrics.get(name, ())]


def raw(vals):
    if not vals:
        return None
    return ' / '.join((f'{v:.0f}' if v.is_integer() else f'{v:.2f}' for v in vals))

CPU_IDLE_MODES = ('mode="idle"', 'mode="iowait"', 'mode="steal"')


def cpu_usage(m, st):
    cpu = values(m, 'node_cpu_seconds_total')
    idle = [v for lbl, v in m.get('node_cpu_seconds_total', ()) if any((x in lbl for x in CPU_IDLE_MODES))]
    cur = (sum(cpu), sum(idle))
    prev, st['cpu'] = (st.get('cpu'), cur)
    if not prev or cur[0] <= prev[0]:
        return None
    return 100 * (1 - (cur[1] - prev[1]) / (cur[0] - prev[0]))


def mem_usage(m):
    avail = values(m, 'node_memory_MemAvailable_bytes')
    if not avail:
        parts = [values(m, f'node_memory_{k}_bytes') for k in ('Buffers', 'Cached', 'MemFree', 'Slab')]
        avail = [sum((p[0] for p in parts))] if all(parts) else []
    total = values(m, 'node_memory_MemTotal_bytes')
    return 100 * (1 - avail[0] / total[0]) if avail and total and total[0] else None


def gpu_usage(m):
    busy = values(m, 'DCGM_FI_PROF_SM_ACTIVE')
    used = sum(values(m, 'DCGM_FI_DEV_FB_USED'))
    cap = used + sum(values(m, 'DCGM_FI_DEV_FB_FREE')) + sum(values(m, 'DCGM_FI_DEV_FB_RESERVED'))
    return {'gpu': 100 * sum(busy) / len(busy) if busy else None, 'gpu_mem': 100 * used / cap if cap else None, 'gpu_power': raw(values(m, 'DCGM_FI_DEV_POWER_USAGE')), 'gpu_temp': raw(values(m, 'DCGM_FI_DEV_GPU_TEMP'))}


def server_usage(server, st, results):
    errors = []
    node = results[server['node_exporter']]
    if isinstance(node, Exception):
        usage = {'cpu': 'ERR', 'mem': 'ERR'}
        errors.append(node)
    else:
        metrics = parse(node)
        usage = {'cpu': cpu_usage(metrics, st), 'mem': mem_usage(metrics)}
    if server.get('accel_type') == 'gpu':
        url = server.get('accel_exporter')
        if url:
            page = results[url]
            if isinstance(page, Exception):
                errors.append(page)
                usage.update({key: 'ERR' for key in GPU_KEYS})
            else:
                usage.update(gpu_usage(parse(page)))
        else:
            usage.update({key: None for key in GPU_KEYS})
    return usage, errors


def width(s):
    return sum((2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s))


def pad(s, n, right=False):
    sp = ' ' * (n - width(s))
    return sp + s if right else s + sp

COLOR = sys.stdout.isatty()


def c(code, s):
    return f'\x1b[{code}m{s}\x1b[0m' if COLOR else s


def title_bar(total):
    title = ' uDC CPU, GPU MONITOR '
    now = time.strftime(' %Y.%m.%d %a %H:%M:%S %Z ').upper()
    fill = '-' * max(0, total - len(title) - len(now) - 8)
    return f"+-[{c('1;36', title)}]{fill}[{c('1;33', now)}]-+"


def column_name(server):
    host = urlsplit(server['node_exporter']).hostname
    return f"{server['name']} ({host})"


def cell(u, key):
    if isinstance(u, Exception):
        return 'ERR'
    if key not in u:
        return '-'
    v = u[key]
    if v is None:
        return 'N/A'
    return v if isinstance(v, str) else f'{v:.2f}'


def render(columns):
    header = ['항목'] + [column_name(s) for s, _, _ in columns]
    body = [[f'{i + 1}. {label}'] + [cell(u, key) for _, u, _ in columns] for i, (key, label) in enumerate(ROWS)]
    widths = [max((width(part) for r in [header] + body for part in r[j].split('\n'))) for j in range(len(header))]
    sep = '+' + '+'.join(('-' * (x + 2) for x in widths)) + '+'

    def lines(r):
        cells = [v.split('\n') for v in r]
        height = max((len(c) for c in cells))
        return ['| ' + ' | '.join((pad(c[k] if k < len(c) else '', widths[j], right=j > 0) for j, c in enumerate(cells))) + ' |' for k in range(height)]
    out = [title_bar(len(sep)), *lines(header), sep.replace('-', '=')]
    start = 0
    for section in SECTIONS:
        out += [ln for r in body[start:start + len(section)] for ln in lines(r)] + [sep]
        start += len(section)
    errs = [f'  {column_name(s)}: {e}' for s, _, errors in columns for e in errors]
    if errs:
        out += ['errors:'] + errs
    return '\n'.join(out)


def main():
    p = argparse.ArgumentParser(description='CPU+GPU 서버 자원 모니터')
    p.add_argument('-n', '--interval', type=float, default=1.0, help='N초마다 갱신(기본1, 0이면 1회 출력)')
    p.add_argument('-c', '--config', default=os.environ.get('UDC_CONFIG', DEFAULT_CONFIG), help='서버 목록 설정 파일(기본: 실행 파일과 같은 폴더의 servers.json)')
    a = p.parse_args()
    if not math.isfinite(a.interval) or a.interval < 0:
        p.error("interval must be finite and non-negative")
    cfg = load_config(a.config)
    state = [{} for _ in cfg['servers']]
    workers = sum(1 + bool(s.get('accel_type') == 'gpu' and s.get('accel_exporter')) for s in cfg['servers'])
    with ThreadPoolExecutor(workers) as pool:
        collect(cfg, state, pool)
        time.sleep(FIRST_SAMPLE_SEC)
        if not a.interval:
            print(render(collect(cfg, state, pool)))
            return
        lines = 0
        next_tick = time.monotonic()
        sys.stdout.write('\x1b[?7l')
        try:
            while True:
                t = render(collect(cfg, state, pool))
                up = f'\x1b[{lines}A' if lines else ''
                sys.stdout.write(up + '\r' + t.replace('\n', '\x1b[K\n') + '\x1b[K\n\x1b[J')
                sys.stdout.flush()
                lines = t.count('\n') + 1
                next_tick += a.interval
                delay = next_tick - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_tick = time.monotonic()
        except KeyboardInterrupt:
            pass
        finally:
            sys.stdout.write('\x1b[?7h')
            sys.stdout.flush()

if __name__ == '__main__':
    main()
