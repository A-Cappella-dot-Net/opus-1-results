#!/usr/bin/env python3
"""
Reads the HdrHistogram interval logs (*.hlog) written by StatsReporter and writes a self-contained HTML report
(no third-party packages, charts are inline SVG):

  * a table per metric: samples, min, p50, p90, p99, p99.9, p99.99, max, merged over all (kept) intervals
  * per interval p50/p90/p99 over time: is the run stable, did something step?
  * the percentile distribution (the usual "HDR plot", x = 1/(1-p)) of all metrics together
  * the latency distribution (histogram of the merged samples) of each metric, in fine bins

Intervals are merged exactly (the logs hold the complete histograms), so the interval length does not matter.

Usage:
  python tools/hlog-report.py RUN_DIR [-o report.html] [--skip-minutes M] [--skip-intervals N] [--title T]
                                    [--metrics exchange.d,lh.d10,...]

RUN_DIR holds one directory per component (exchange, lh, market-maker, ...) with the copied logs, as for the
DATAPOINT analysis; the component name is the directory above 'logs' (or above the .hlog file).
A metric is named <component>.<tag>, e.g. lh.d21, market-maker.d10, exchange.d.

Processes on different hosts: when the processes of a run were split over duras and scorilo, copy each host's logs to its own
folder, <run>-d (duras) and <run>-s (scorilo), e.g. logs-ds1y-d and logs-ds1y-s, and give the common name: RUN_DIR=logs-ds1y
(if there is no folder of that name, its -d and -s parts are read and merged). Any split works: every component is taken from
the folder that holds it. If the same component and tag exists on both hosts (say an lh on each), the metrics are named
<component>.<tag>@d and @s. The report then goes to <RUN_DIR>-report.html, next to the folders.
Values in the logs are nanoseconds; the report shows microseconds.
"""
import argparse
import base64
import glob
import html
import math
import os
import statistics
import struct
import sys
import zlib

PRIMARY = ["exchange.d", "lh.d10", "lh.d21", "lh.d32", "market-maker.d10"]
PERCENTILES = [50, 90, 99, 99.9, 99.99]


def shown(name):
    """Name used on the page: the component prefix is shortened (market-maker -> mm, exchange -> ex)."""
    for long, short in (("market-maker.", "mm."), ("exchange.", "ex.")):
        if name.startswith(long):
            return short + name[len(long):]
    return name
COLORS = ["#2a6fdb", "#d9822b", "#2e9d5b", "#c0392b", "#8e44ad", "#16a0a8", "#7f8c8d", "#b8860b"]


# ---------------------------------------------------------------- HdrHistogram V2 (compressed) decoding
def _zigzag_varint(buf, pos):
    """HdrHistogram's ZigZagEncoding.getLong: LEB128 (at most 9 bytes, the 9th holds 8 bits), then zigzag."""
    value = 0
    shift = 0
    for i in range(9):
        b = buf[pos]
        pos += 1
        if i < 8:
            value |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        else:
            value |= b << 56
    return (value >> 1) ^ -(value & 1), pos


def decode_histogram(encoded):
    """Returns (values, counts): the lowest equivalent value of every non-empty bucket and its count."""
    raw = base64.b64decode(encoded)
    cookie, length = struct.unpack(">ii", raw[:8])
    # the 0x10 bit of the word-size byte only marks the zero-run encoding, so ignore it
    if (cookie & ~0xF0) != 0x1C849304:
        raise ValueError("unsupported histogram encoding 0x%08x (expected V2 compressed)" % (cookie & 0xFFFFFFFF))
    data = zlib.decompress(raw[8:8 + length])
    inner_cookie, payload_len, _norm, sig_digits = struct.unpack(">iiii", data[:16])
    if (inner_cookie & ~0xF0) != 0x1C849303:
        raise ValueError("unsupported inner encoding 0x%08x" % (inner_cookie & 0xFFFFFFFF))
    lowest, _highest = struct.unpack(">qq", data[16:32])
    payload = data[40:40 + payload_len]

    unit_magnitude = int(math.floor(math.log2(lowest)))
    largest_single_unit = 2 * 10 ** sig_digits
    sub_bucket_count_magnitude = int(math.ceil(math.log2(largest_single_unit)))
    half_magnitude = max(sub_bucket_count_magnitude, 1) - 1
    half_count = 1 << half_magnitude

    values, counts = [], []
    index = 0
    pos = 0
    while pos < len(payload):
        v, pos = _zigzag_varint(payload, pos)
        if v < 0:
            index += -v          # a run of empty buckets
            continue
        if v > 0:
            bucket = (index >> half_magnitude) - 1
            sub = (index & (half_count - 1)) + half_count
            if bucket < 0:
                sub -= half_count
                bucket = 0
            values.append(sub << (bucket + unit_magnitude))
            counts.append(v)
        index += 1
    return values, counts


# ---------------------------------------------------------------- log reading
class Metric:
    def __init__(self, name, host=""):
        self.name = name
        self.host = host
        self.intervals = []   # (start_sec, length_sec, {value: count})

    def merged(self, keep):
        total = {}
        for iv in keep:
            for v, c in iv[2].items():
                total[v] = total.get(v, 0) + c
        return total


# Host letters used as the suffix of a run's folders when its processes run on several hosts (d = duras, s = scorilo).
HOST_LETTERS = "ds"


def host_of(path):
    """'d' for a folder named ...-d, 's' for ...-s, else '' (the run's folder holds all the processes)."""
    name = os.path.basename(os.path.normpath(path))
    return name[-1] if len(name) > 2 and name[-2] == "-" and name[-1] in HOST_LETTERS else ""


def run_parts(path):
    """The folders of one run as [(folder, host)]: the folder itself, or - when there is none - its host parts
    <path>-d and <path>-s that exist. A run can have its processes split over the hosts in any way: every
    component (exchange, lh, market-maker, ...) is read from whichever folder holds it. Empty if nothing is found."""
    if os.path.isdir(path):
        return [(path, host_of(path))]
    return [(path + "-" + h, h) for h in HOST_LETTERS if os.path.isdir(path + "-" + h)]


def read_logs(run):
    """run: a folder, a run path whose host parts <run>-d / <run>-s exist, or a list of (folder, host).
    Metrics are named <component>.<tag>. If the same component and tag is found on two hosts, both are renamed
    <component>.<tag>@<host> so that nothing is mixed up."""
    parts = run if isinstance(run, list) else run_parts(run)
    if not parts:
        sys.exit("run not found: %s (nor %s-d / %s-s)" % (run, run, run))
    found = {}    # name -> {host: Metric}
    for run_dir, host in parts:
        files = sorted(glob.glob(os.path.join(run_dir, "**", "*.hlog"), recursive=True))
        for path in files:
            parent = os.path.basename(os.path.dirname(path))
            if parent == "logs":
                parent = os.path.basename(os.path.dirname(os.path.dirname(path)))
            component = parent if os.path.abspath(os.path.dirname(path)) != os.path.abspath(run_dir) else "run"
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or line[0] in "#\"":
                        continue
                    tag = "untagged"
                    if line.startswith("Tag="):
                        tag, line = line[4:].split(",", 1)
                    fields = line.split(",")
                    if len(fields) < 4:
                        continue
                    start, length, _max, encoded = float(fields[0]), float(fields[1]), fields[2], fields[3]
                    try:
                        values, counts = decode_histogram(encoded)
                    except Exception as e:   # one bad line should not lose the run
                        print("skipping a line of %s: %s" % (path, e), file=sys.stderr)
                        continue
                    name = component + "." + tag
                    m = found.setdefault(name, {}).setdefault(host, Metric(name, host))
                    m.intervals.append((start, length, dict(zip(values, counts))))
    if not found:
        sys.exit("no *.hlog files under " + ", ".join(d for d, _ in parts))
    metrics = {}
    for name, by_host in found.items():
        for host, m in by_host.items():
            if len(by_host) > 1:
                m.name = "%s@%s" % (name, host or "?")
            m.intervals.sort(key=lambda iv: iv[0])
            metrics[m.name] = m
    return metrics


def hosts_summary(metrics):
    """e.g. 'd: lh, market-maker; s: exchange' - which host's folder each component came from (empty for single-host runs)."""
    by_host = {}
    for m in metrics.values():
        by_host.setdefault(m.host, set()).add(m.name.split(".")[0])
    if set(by_host) <= {""}:
        return ""
    return "; ".join("%s: %s" % (h or "?", ", ".join(sorted(c))) for h, c in sorted(by_host.items()))


# ---------------------------------------------------------------- statistics
def percentile(sorted_items, total, p):
    """sorted_items: [(value, count)] ascending; value is the lowest equivalent value (ns)."""
    target = total * p / 100.0
    cum = 0
    for v, c in sorted_items:
        cum += c
        if cum >= target:
            return v
    return sorted_items[-1][0]


def summarize(hist):
    items = sorted(hist.items())
    total = sum(c for _, c in items)
    row = {"n": total, "min": items[0][0], "max": items[-1][0]}
    for p in PERCENTILES:
        row[p] = percentile(items, total, p)
    return row


def select_intervals(m, skip_intervals=0, skip_minutes=0.0, skip_last=0, keep_partial=False, auto_warmup=True):
    """Returns (complete, cut, keep): the complete intervals of metric m, the index from which the run counts as warmed
    up, and the intervals to merge.

    The last interval is written when the process stops, so it is usually partial (and often includes the shutdown or the
    exchange's close phase): intervals with fewer than 90% of the samples of a full one are dropped, unless keep_partial.
    The warm-up end is detected from the percentiles (see stable_start) unless auto_warmup is False; skip_intervals and
    skip_minutes can only make it later."""
    t0 = m.intervals[0][0]
    full = max(sum(iv[2].values()) for iv in m.intervals)
    complete = m.intervals if keep_partial else [iv for iv in m.intervals if sum(iv[2].values()) >= 0.9 * full]
    cut = stable_start(complete) if auto_warmup else 0
    cut = max(cut, skip_intervals)
    keep = [iv for i, iv in enumerate(complete) if i >= cut and iv[0] - t0 >= skip_minutes * 60.0]
    if skip_last:
        keep = keep[:max(0, len(keep) - skip_last)]
    if not keep:
        print("%s: nothing left after skipping, using everything" % m.name, file=sys.stderr)
        keep = complete
        cut = 0
    return complete, cut, keep


def interval_values(intervals, p):
    """The p-th percentile (us) of every interval."""
    out = []
    for _start, _length, hist in intervals:
        items = sorted(hist.items())
        total = sum(c for _, c in items)
        out.append(percentile(items, total, p) / 1000.0 if total else float("nan"))
    return out


def stable_start(intervals, ps=(50, 90, 99), rel_tol=0.04, k=3.0):
    """Index of the first interval from which the run is warmed up, as seen in the per-interval percentiles.

    For every percentile in ps the late part of the run (its second half) gives the reference value and the noise
    (1.4826 x MAD). An interval is 'in band' if it is within max(k x noise, rel_tol x reference) of the reference. The
    percentile is stable from the first interval s whose next three intervals are all in band and for which at least 90%
    of all later intervals are in band. The run is stable from the latest such index over the percentiles, so a slow
    p99 that is still settling after p50 and p90 have settled is respected. Returns 0 for runs that are too short."""
    n = len(intervals)
    if n < 8:
        return 0
    start = 0
    for p in ps:
        vals = interval_values(intervals, p)
        late = vals[n // 2:]
        ref = statistics.median(late)
        noise = statistics.median(abs(v - ref) for v in late) * 1.4826
        tol = max(k * noise, rel_tol * ref)
        ok = [abs(v - ref) <= tol for v in vals]
        s_p = n // 2                      # never discard more than the first half
        for s in range(0, n // 2 + 1):
            tail = ok[s:]
            if all(ok[s:s + 3]) and sum(tail) >= 0.9 * len(tail):
                s_p = s
                break
        start = max(start, s_p)
    return start


# ---------------------------------------------------------------- svg helpers
W, H = 560, 240
ML, MR, MT, MB = 52, 12, 14, 34


def nice_ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=raw)
    first = math.ceil(lo / step) * step
    ticks = []
    t = first
    while t <= hi + 1e-9:
        ticks.append(round(t, 10))
        t += step
    return ticks


def fmt(v):
    if v >= 100:
        return "%d" % round(v)
    if v >= 10:
        return "%.1f" % v
    return "%.2g" % v if v < 1 else "%.1f" % v


def chart(title, xlabel, ylabel, series, x_ticks=None, x_range=None, y_range=None, xmap=None, area=False,
          w=None, h=None, annotations=None):
    """series: [(label, color, [(x, y), ...])]. xmap transforms x for placement (e.g. log); x_ticks: [(x, label)].
    w, h: size of the drawing (the module values W, H by default).
    annotations: [(x, y, text, color)], a dot at (x, y) with the text beside it (drawn over the series)."""
    W, H = w or globals()["W"], h or globals()["H"]
    xs = [x for _, _, pts in series for x, _ in pts]
    ys = [y for _, _, pts in series for _, y in pts]
    if not xs:
        return ""
    xmap = xmap or (lambda x: x)
    x0, x1 = x_range if x_range else (min(xs), max(xs))
    y0, y1 = y_range if y_range else (0, max(ys) * 1.05 or 1)
    if x1 == x0:
        x1 = x0 + 1
    if y1 == y0:
        y1 = y0 + 1
    px = lambda x: ML + (xmap(x) - xmap(x0)) / (xmap(x1) - xmap(x0)) * (W - ML - MR)
    py = lambda y: H - MB - (y - y0) / (y1 - y0) * (H - MT - MB)
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="%s">' % (W, H, html.escape(title))]
    for t in nice_ticks(y0, y1):
        out.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="grid"/>' % (ML, W - MR, py(t), py(t)))
        out.append('<text x="%d" y="%.1f" class="tick" text-anchor="end">%s</text>' % (ML - 5, py(t) + 3, fmt(t)))
    if x_ticks is None:
        x_ticks = [(t, fmt(t)) for t in nice_ticks(x0, x1)]
    for t, label in x_ticks:
        if x0 <= t <= x1:
            out.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" class="grid"/>' % (px(t), px(t), MT, H - MB))
            out.append('<text x="%.1f" y="%d" class="tick" text-anchor="middle">%s</text>' % (px(t), H - MB + 14, html.escape(label)))
    out.append('<text x="%d" y="%d" class="axis" text-anchor="middle">%s</text>' % ((ML + W - MR) // 2, H - 4, html.escape(xlabel)))
    out.append('<text x="12" y="%d" class="axis" text-anchor="middle" transform="rotate(-90 12 %d)">%s</text>' % ((MT + H - MB) // 2, (MT + H - MB) // 2, html.escape(ylabel)))
    for label, color, pts in series:
        pts = [(x, y) for x, y in pts if x0 <= x <= x1 or True]
        if not pts:
            continue
        d = " ".join("%.1f,%.1f" % (px(x), min(max(py(y), MT), H - MB)) for x, y in pts)
        if area:
            out.append('<polygon points="%.1f,%.1f %s %.1f,%.1f" fill="%s" fill-opacity="0.25" stroke="none"/>' % (px(pts[0][0]), py(y0), d, px(pts[-1][0]), py(y0), color))
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.6"/>' % (d, color))
    for ax, ay, text, color in annotations or []:
        left = px(ax) < W * 0.72
        out.append('<circle cx="%.1f" cy="%.1f" r="3.2" style="fill:%s"/>' % (px(ax), py(ay), color))
        out.append('<text x="%.1f" y="%.1f" text-anchor="%s" style="fill:%s;font-size:11px;font-weight:600">%s</text>' % (
            px(ax) + (7 if left else -7), py(ay) + 4, "start" if left else "end", color, html.escape(text)))
    # legend
    if len(series) > 1 or series[0][0]:
        lx = ML + 8
        for i, (label, color, _) in enumerate(series):
            if not label:
                continue
            out.append('<rect x="%d" y="%d" width="10" height="3" fill="%s"/>' % (lx, MT + 4 + i * 13, color))
            out.append('<text x="%d" y="%d" class="legend">%s</text>' % (lx + 14, MT + 9 + i * 13, html.escape(label)))
    out.append("</svg>")
    return "\n".join(out)


# ---------------------------------------------------------------- report sections
def interval_series(name, intervals, cut):
    """Percentiles of every complete interval; the grey line marks where the run counts as warmed up (interval cut)."""
    series = []
    first = intervals[0][0]
    for p, color in ((50, COLORS[0]), (90, COLORS[1]), (99, COLORS[3])):
        pts = []
        for start, length, hist in intervals:
            items = sorted(hist.items())
            total = sum(c for _, c in items)
            if total:
                pts.append(((start - first) / 60.0, percentile(items, total, p) / 1000.0))
        series.append(("p%d" % p, color, pts))
    ymax = max(y for _, _, pts in series for _, y in pts) * 1.1
    if cut > 0:
        x = (intervals[cut][0] - first) / 60.0
        series.append(("stable from here", "#7f8c8d", [(x, 0), (x, ymax)]))
    return chart(name + ": percentiles per interval", "minutes into the run", "latency (us)", series,
                 y_range=(0, ymax))


def percentile_curve(selected):
    series = []
    ymax = 0
    for i, (name, hist) in enumerate(selected):
        items = sorted(hist.items())
        total = sum(c for _, c in items)
        pts = []
        cum = 0
        for v, c in items:
            cum += c
            p = cum / total
            if p >= 1.0:
                p = 1 - 0.5 / total
            pts.append((1.0 / (1.0 - p), v / 1000.0))
        # keep the curve small: thin out points that are very close on the log axis
        thin, last = [], None
        for x, y in pts:
            key = round(math.log10(x) * 60)
            if key != last:
                thin.append((x, y))
                last = key
        series.append((name, COLORS[i % len(COLORS)], thin))
        ymax = max(ymax, max(y for _, y in thin))
    if not series or not any(pts for _, _, pts in series):
        return ""
    xmax = max(x for _, _, pts in series for x, _ in pts)
    ticks = [(10 ** k, ("%g%%" % (100 * (1 - 10 ** -k)))) for k in range(0, int(math.log10(xmax)) + 2)]
    ticks[0] = (1, "0%")
    return chart("Percentile distribution", "percentile", "latency (us)", series, x_ticks=ticks,
                 x_range=(1, max(xmax, 10)), y_range=(0, ymax * 1.05), xmap=math.log10)


def distribution_chart(name, hist, color):
    items = sorted(hist.items())
    total = sum(c for _, c in items)
    p999 = percentile(items, total, 99.9) / 1000.0
    lo = items[0][0] / 1000.0
    hi = max(p999 * 1.05, lo + 1)
    nb = 120
    width = (hi - lo) / nb
    bins = [0.0] * nb
    for v, c in items:
        u = v / 1000.0
        if u >= hi:
            continue
        bins[min(int((u - lo) / width), nb - 1)] += c
    pts = [(lo + (i + 0.5) * width, 100.0 * b / total / width) for i, b in enumerate(bins)]
    return chart(name + ": distribution up to p99.9", "latency (us)", "% of samples per us", [("", color, pts)],   # no legend: the card has the name
                 x_range=(lo, hi), area=True)


CSS = """
:root{--bg:#fff;--fg:#1c2330;--muted:#5f6b7a;--grid:#e3e7ee;--card:#f6f8fb}
@media (prefers-color-scheme:dark){:root{--bg:#10141b;--fg:#e6eaf0;--muted:#97a3b3;--grid:#273041;--card:#171d27}}
body{margin:0;padding:20px 16px 40px;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;max-width:1200px;margin-inline:auto}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px}p.note{color:var(--muted);margin:2px 0 10px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:5px 9px;text-align:right;border-bottom:1px solid var(--grid)}
th:first-child,td:first-child{text-align:left}th{color:var(--muted);font-weight:600}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px}
.card{background:var(--card);border-radius:8px;padding:8px}.name{font-weight:600;font-size:13px;text-align:center}
.card.small{max-width:520px}
svg{width:100%;height:auto}.grid{stroke:var(--grid);stroke-width:1}.tick,.legend{fill:var(--muted);font-size:10px}.axis{fill:var(--muted);font-size:11px}
"""


def select_names(metrics, wanted):
    """The metrics to report: the wanted names that exist, where a name that exists only as <name>@<host> (the same
    component and tag on two hosts) stands for all of its hosts. Falls back to every metric."""
    names = []
    for n in wanted:
        if n in metrics and metrics[n].intervals:
            names.append(n)
        else:
            names += sorted(k for k in metrics if k.startswith(n + "@") and metrics[k].intervals)
    return names or sorted(metrics)


def build_report(run_dir, metrics, args):
    names = select_names(metrics, args.metrics.split(",") if args.metrics else PRIMARY)
    kept, merged, complete, cut = {}, {}, {}, {}
    for n in names:
        complete[n], cut[n], kept[n] = select_intervals(metrics[n], args.skip_intervals, args.skip_minutes,
                                                        args.skip_last, args.keep_partial, not args.no_auto_warmup)
        merged[n] = metrics[n].merged(kept[n])

    h = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>",
         "<title>%s</title><style>%s</style>" % (html.escape(args.title or os.path.basename(os.path.abspath(run_dir))), CSS),
         "<h1>%s</h1>" % html.escape(args.title or os.path.basename(os.path.abspath(run_dir))),
         "<p class=note>%s%s. Values in microseconds, merged exactly over the kept intervals. Warm-up is detected per metric: "
         "the run counts as warmed up from the first interval after which p50, p90 and p99 stay within a noise band around "
         "their late-run value (%s)." % (html.escape(os.path.abspath(run_dir)),
                                        (" - processes by host folder (%s)" % html.escape(hosts_summary(metrics))) if hosts_summary(metrics) else "",
                                        "automatic detection off" if args.no_auto_warmup else "see the column 'stable from'")]

    h.append("<h2>Summary</h2><table><tr><th>metric</th><th>stable from (min)</th><th>intervals</th><th>samples</th><th>min</th>")
    h.append("".join("<th>p%g</th>" % p for p in PERCENTILES) + "<th>max</th></tr>")
    for n in names:
        s = summarize(merged[n])
        h.append("<tr><td>%s</td><td>%.0f</td><td>%d</td><td>%d</td><td>%s</td>%s<td>%s</td></tr>" % (
            html.escape(shown(n)), (kept[n][0][0] - complete[n][0][0]) / 60.0, len(kept[n]), s["n"], fmt(s["min"] / 1000.0),
            "".join("<td>%s</td>" % fmt(s[p] / 1000.0) for p in PERCENTILES), fmt(s["max"] / 1000.0)))
    h.append("</table>")

    h.append("<h2>Percentile distribution</h2><p class=note>Latency at each percentile, after the warm-up; the right edge is the tail.</p>")
    h.append("<div class=\"card small\">%s</div>" % percentile_curve([(shown(n), merged[n]) for n in names]))

    h.append("<h2>Latency distribution</h2><p class=note>Samples after the warm-up only, 120 bins up to p99.9. Several humps mean several modes.</p><div class=grid2>")
    for i, n in enumerate(names):
        h.append("<div class=card><div class=name>%s</div>%s</div>" % (html.escape(shown(n)), distribution_chart(shown(n), merged[n], COLORS[i % len(COLORS)])))
    h.append("</div>")

    h.append("<h2>Stability over time</h2><p class=note>p50, p90 and p99 of every interval. A flat line is a stable run; a step is a change of state.</p><div class=grid2>")
    for n in names:
        h.append("<div class=card><div class=name>%s</div>%s</div>" % (html.escape(shown(n)), interval_series(shown(n), complete[n], cut[n])))
    h.append("</div>")
    return "\n".join(h)


def main():
    ap = argparse.ArgumentParser(description="HTML report from HdrHistogram interval logs (*.hlog)")
    ap.add_argument("run_dir")
    ap.add_argument("-o", "--output", default=None)
    ap.add_argument("--skip-minutes", type=float, default=0.0, help="drop intervals starting in the first M minutes of each metric")
    ap.add_argument("--skip-intervals", type=int, default=0, help="drop the first N intervals of each metric")
    ap.add_argument("--skip-last", type=int, default=0, help="drop the last N complete intervals of each metric")
    ap.add_argument("--keep-partial", action="store_true", help="keep partial intervals (default: drop intervals with under 90%% of a full interval's samples)")
    ap.add_argument("--no-auto-warmup", action="store_true", help="do not detect the end of the warm-up from the percentiles; --skip-* only")
    ap.add_argument("--title", default=None)
    ap.add_argument("--metrics", default=None, help="comma separated, default: exchange.d,lh.d10,lh.d21,lh.d32,market-maker.d10")
    args = ap.parse_args()
    parts = run_parts(args.run_dir)
    metrics = read_logs(parts if parts else args.run_dir)
    if args.output:
        out = args.output
    elif len(parts) == 1 and parts[0][0] == args.run_dir:
        out = os.path.join(args.run_dir, "hlog-report.html")
    else:   # a run split over host folders: next to them
        base = os.path.normpath(args.run_dir)
        out = base + "-report.html"
    if len(parts) > 1 or (parts and parts[0][0] != args.run_dir):
        print("run folders: " + ", ".join(d for d, _ in parts))
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_report(args.run_dir, metrics, args))
    print("metrics: " + ", ".join("%s(%d)" % (n, len(m.intervals)) for n, m in sorted(metrics.items())))
    print("wrote " + out)


if __name__ == "__main__":
    main()
