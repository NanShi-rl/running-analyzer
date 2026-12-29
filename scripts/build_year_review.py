"""Build web/year_review_2026.html: a fully self-contained (no CDN, no JS) year-end review.

Usage: python3 scripts/build_year_review.py
Re-run after adding new runs to data/running_records.csv.
"""

import csv
import datetime as dt
import json
import math
import os
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

YEAR = 2026
GOAL_NEXT_YEAR_KM = 1500

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_FILE = os.path.join(ROOT, "data", "running_records.csv")
OUT_FILE = os.path.join(ROOT, "web", f"year_review_{YEAR}.html")


def to_sec(s):
    if not s:
        return 0
    parts = [int(p) for p in s.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def fmt_pace(sec_per_km):
    sec = int(round(sec_per_km))
    return f"{sec // 60}:{sec % 60:02d}"


def fmt_hms(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def fmt_ms(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def fmt_date(d):
    return f"{d:%b} {d.day}"


def fmt_date_zh(d):
    return f"{d.month}月{d.day}日"


def bi(en, zh):
    """Bilingual text: both versions are emitted, CSS shows the active one."""
    return f'<span class="l-en">{en}</span><span class="l-zh">{zh}</span>'


def round_half_up(x, places):
    q = Decimal(1).scaleb(-places)
    return Decimal(str(round(x, 6))).quantize(q, rounding=ROUND_HALF_UP)


def load_runs():
    runs = []
    with open(CSV_FILE, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not r["date"].startswith(str(YEAR)):
                continue
            raw = r.get("splits_by_km_json") or ""
            try:
                splits = json.loads(raw) if raw else []
            except ValueError:
                splits = []
            st = r["start_time"] or None
            runs.append({
                "date": dt.date.fromisoformat(r["date"]),
                "start": st,
                "hour": int(st[:2]) if st else None,
                "minute_of_day": int(st[:2]) * 60 + int(st[3:5]) if st else None,
                "outdoor": r["activity_type"] == "户外跑步",
                "interval": "间歇跑" in (r["training_type"] or ""),
                "km": float(r["distance_km"]),
                "sec": to_sec(r["active_duration"]),
                "splits": splits,
            })
    return runs


def best_window(run, target):
    """Same rule as web/app.js findBestContinuousTime. Returns seconds or None."""
    valid = [s for s in run["splits"] if s and to_sec(s.get("duration")) > 0]
    best = None
    if len(valid) >= target:
        for i in range(len(valid) - target + 1):
            win = valid[i:i + target]
            dist = sum(float(s.get("distance_km") or 1) for s in win)
            t = sum(to_sec(s["duration"]) for s in win)
            if dist >= target * 0.98 and (best is None or t < best):
                best = t
    if best is not None:
        return best
    km, sec = run["km"], run["sec"]
    if target * 0.96 <= km <= target * 1.08 and sec > 0:
        return round(sec * target / km) if km >= target else sec
    return None


def outdoor_pbs(runs):
    pool = [r for r in runs if r["outdoor"] and not r["interval"]]

    def best_time(target):
        found = [(t, r) for r in pool if (t := best_window(r, target)) is not None]
        return min(found, key=lambda x: x[0]) if found else None

    d5, d10 = best_time(5), best_time(10)
    far = max(pool, key=lambda r: r["km"])
    cards = [
        (bi("Fastest 5K", "最快 5K"), fmt_ms(d5[0]),
         bi(f"{fmt_pace(d5[0] / 5)}/km &middot; {fmt_date(d5[1]['date'])}",
            f"{fmt_pace(d5[0] / 5)}/公里 &middot; {fmt_date_zh(d5[1]['date'])}")),
        (bi("Fastest 10K", "最快 10K"), fmt_hms(d10[0]) if d10[0] >= 3600 else fmt_ms(d10[0]),
         bi(f"{fmt_pace(d10[0] / 10)}/km &middot; {fmt_date(d10[1]['date'])}",
            f"{fmt_pace(d10[0] / 10)}/公里 &middot; {fmt_date_zh(d10[1]['date'])}")),
        (bi("Longest distance", "最远距离"), bi(f"{far['km']:.2f} km", f"{far['km']:.2f} 公里"),
         bi(f"{fmt_hms(far['sec'])} &middot; {fmt_date(far['date'])}",
            f"{fmt_hms(far['sec'])} &middot; {fmt_date_zh(far['date'])}")),
    ]
    return "\n".join(
        f'<div class="mini"><div class="lbl">{a}</div><div class="val">{b}</div><div class="sub">{c}</div></div>'
        for a, b, c in cards
    )


def clock_chart(runs):
    """24h clock face: one radial bar per start hour (0 at top, clockwise), earliest/latest start marked."""
    counts = [0] * 24
    for r in runs:
        if r["hour"] is not None:
            counts[r["hour"]] += 1
    mx = max(counts)
    cx = cy = 165
    face, r0, rmax, rl = 150, 34, 100, 120

    def pt(r, deg):
        a = math.radians(deg)
        return cx + r * math.sin(a), cy - r * math.cos(a)

    svg = [f'<svg viewBox="0 0 {2 * cx} {2 * cy}" role="img" aria-label="Run start time distribution on a 24-hour clock">']
    svg.append(f'<circle cx="{cx}" cy="{cy}" r="{face}" class="face"/>')
    for i in range(24):  # hour ticks; longer at 00/06/12/18
        major = i % 6 == 0
        x1, y1 = pt(face - (18 if major else 9), i * 15)
        x2, y2 = pt(face - 3, i * 15)
        svg.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" class="{"tk major" if major else "tk"}"/>')
    for h, c in enumerate(counts):
        r1 = r0 + 2 + (rmax - r0 - 2) * c / mx
        a0, a1 = h * 15 + 0.8, (h + 1) * 15 - 0.8
        p = lambda r, a: "%.1f %.1f" % pt(r, a)
        d = f"M {p(r0, a0)} L {p(r1, a0)} A {r1:.1f} {r1:.1f} 0 0 1 {p(r1, a1)} L {p(r0, a1)} A {r0} {r0} 0 0 0 {p(r0, a0)} Z"
        cls = "cb peak" if c == mx else ("cb" if c else "cb zero")
        svg.append(f'<path d="{d}" class="{cls}"/>')
    for h in range(0, 24, 3):  # numerals sit on the hour tick, i.e. at h * 15 degrees
        x, y = pt(rl, h * 15)
        cls = "ax big" if h % 6 == 0 else "ax"
        svg.append(f'<text x="{x:.1f}" y="{y + 5:.1f}" class="{cls}" text-anchor="middle">{h:02d}</text>')

    timed = [r for r in runs if r["minute_of_day"] is not None]
    early = min(timed, key=lambda r: r["minute_of_day"])
    late = max(timed, key=lambda r: r["minute_of_day"])
    for r, cls, letter in ((early, "mk e", "E"), (late, "mk l", "L")):
        x, y = pt(face, r["minute_of_day"] / 4)  # 1440 min -> 360 deg
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11" class="{cls}"/>')
        svg.append(f'<text x="{x:.1f}" y="{y + 4.5:.1f}" class="mkt" text-anchor="middle">{letter}</text>')
    peak = counts.index(mx)
    hx, hy = pt(r0 - 6, peak * 15 + 7.5)  # clock hand pointing at the peak hour
    svg.append(f'<line x1="{cx}" y1="{cy}" x2="{hx:.1f}" y2="{hy:.1f}" class="hand"/>')
    svg.append(f'<circle cx="{cx}" cy="{cy}" r="6" class="hub"/>')
    svg.append("</svg>")

    total = sum(counts)
    share = lambda rng: sum(counts[h] for h in rng) / total * 100
    info = {
        "CLOCK_SVG": "".join(svg),
        "EARLY": f"{early['start']} &middot; {fmt_date(early['date'])}",
        "LATE": f"{late['start']} &middot; {fmt_date(late['date'])}",
        "EARLY_ZH": f"{early['start']} &middot; {fmt_date_zh(early['date'])}",
        "LATE_ZH": f"{late['start']} &middot; {fmt_date_zh(late['date'])}",
        "PEAK_HOUR": f"{peak:02d}:00",
        "SHARE_AM": f"{share(range(5, 12)):.0f}%",
        "SHARE_PM": f"{share(range(12, 18)):.0f}%",
        "SHARE_EVE": f"{share(range(18, 24)):.0f}%",
    }
    return info


def pace_chart(runs):
    km, sec = defaultdict(float), defaultdict(float)
    for r in runs:
        k = (r["date"].year, r["date"].month)
        km[k] += r["km"]
        sec[k] += r["sec"]
    months = sorted(km)
    paces = [sec[m] / km[m] for m in months]
    W, H, L, R, T, B = 460, 175, 36, 34, 20, 22
    lo = int(min(paces) // 60) * 60
    hi = (int(max(paces) // 60) + 1) * 60
    X = lambda i: L + 16 + (W - L - R - 32) * (i / max(len(months) - 1, 1))  # inset so edge bars stay clear of the axes
    Y = lambda p: T + (H - T - B) * ((p - lo) / (hi - lo))  # faster (lower) is higher on screen
    # right axis: distance in km; scaled so the tallest month fills about 55% of the plot
    km_max = int(math.ceil(max(km.values()) / 0.55 / 100.0)) * 100
    KY = lambda v: (H - B) - (H - T - B) * v / km_max
    svg = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Average pace and distance by month">']
    for s in range(lo, hi + 1, 60):
        svg.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(s):.1f}" y2="{Y(s):.1f}" class="grid"/>')
        svg.append(f'<text x="{L - 6}" y="{Y(s) + 3.5:.1f}" class="ax" text-anchor="end">{s // 60}:00</text>')
    for v in range(0, km_max + 1, km_max // 4):
        svg.append(f'<line x1="{W - R}" x2="{W - R + 4}" y1="{KY(v):.1f}" y2="{KY(v):.1f}" class="kt"/>')
        svg.append(f'<text x="{W - R + 7}" y="{KY(v) + 3.5:.1f}" class="ax km" text-anchor="start">{v}</text>')
    svg.append(f'<text x="{W - R + 7}" y="{T - 9}" class="ax km" text-anchor="start">km</text>')
    for i, m in enumerate(months):
        top = KY(km[m])
        svg.append(f'<rect x="{X(i) - 11:.1f}" y="{top:.1f}" width="22" height="{H - B - top:.1f}" rx="2" class="bar"/>')
        # May's bar is tiny and the pace dot sits on it, so its number goes beside the bar
        kx, ky, kanc = (X(i) + 13, H - B - 2, "start") if i == 0 else (X(i), top - 3, "middle")
        svg.append(f'<text x="{kx:.1f}" y="{ky:.1f}" class="ax km" text-anchor="{kanc}">{km[m]:.0f}</text>')
    pts = " ".join(f"{X(i):.1f},{Y(p):.1f}" for i, p in enumerate(paces))
    svg.append(f'<polyline points="{pts}" class="line"/>')
    for i, (m, p) in enumerate(zip(months, paces)):
        svg.append(f'<circle cx="{X(i):.1f}" cy="{Y(p):.1f}" r="3.5" class="dot"/>')
        lx, ly, anc = (X(i) + 9, Y(p) - 6, "start") if i == 0 else (X(i), Y(p) - 8, "middle")
        svg.append(f'<text x="{lx:.1f}" y="{ly:.1f}" class="pt" text-anchor="{anc}">{fmt_pace(p)}</text>')
        svg.append(f'<text x="{X(i):.1f}" y="{H - 6}" class="ax l-en" text-anchor="middle">{dt.date(m[0], m[1], 1):%b}</text>')
        svg.append(f'<text x="{X(i):.1f}" y="{H - 6}" class="ax l-zh" text-anchor="middle">{m[1]}月</text>')
    svg.append("</svg>")
    return "".join(svg), paces, months


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{YEAR}} Running Year in Review</title>
<style>
:root{--bg:#0b1020;--card:#151c33;--line:#26304f;--text:#eef1fb;--mut:#8f9bbd;--acc:#ff7a45;--acc2:#ffb14a;--ok:#4cd7a0;--pur:#a98bff}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font:14px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;padding:16px}
main{max-width:980px;margin:0 auto;display:grid;gap:12px}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.card{--a:var(--acc);background:linear-gradient(160deg,color-mix(in srgb,var(--a) 16%,var(--card)),var(--card) 65%);border:1px solid var(--line);border-top:3px solid var(--a);border-radius:14px;padding:14px 16px}
.c-orange{--a:#ff7a45}.c-green{--a:#4cd7a0}.c-blue{--a:#5aa9ff}.c-pink{--a:#ff6fa5}.c-violet{--a:#b79bff}.c-cyan{--a:#35d0e0}.c-gold{--a:#ffc24a}.c-lime{--a:#b6e35a}
h2{font-size:.78rem;text-transform:uppercase;letter-spacing:.1em;color:var(--a);margin-bottom:8px}
.lbl{color:var(--mut);font-size:.7rem;text-transform:uppercase;letter-spacing:.08em}
.val{font-size:1.5rem;font-weight:700;line-height:1.2;margin-top:2px;color:var(--a)}
.sub{color:var(--mut);font-size:.75rem;margin-top:1px}
.hero{display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center}
.eyebrow{letter-spacing:.2em;text-transform:uppercase;color:var(--acc);font-size:.72rem;font-weight:600}
.big{font-size:4.2rem;font-weight:800;line-height:1.05;margin-top:4px;background:linear-gradient(135deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}
.unit{color:var(--mut);font-size:.95rem}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.stats .card{display:flex;flex-direction:column;justify-content:center}
.clock{display:flex;align-items:center;gap:14px}
.clock svg{width:225px;flex:none}
.legend{display:grid;gap:8px;font-size:.8rem;min-width:0}
.legend .k{color:var(--mut);font-size:.68rem;text-transform:uppercase;letter-spacing:.06em}
.legend b{font-size:.95rem}
.dotk{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}
.shares{display:flex;gap:6px;flex-wrap:wrap}
.shares>span{background:#0f1529;border:1px solid var(--line);border-radius:999px;padding:1px 8px;font-size:.72rem;color:var(--mut)}
.shares b{color:var(--text);font-size:.72rem}
svg{display:block}
svg .face{fill:#0b1226;stroke:var(--a);stroke-width:4}
svg .tk{stroke:var(--mut);stroke-width:1.5}
svg .tk.major{stroke:var(--text);stroke-width:3}
svg .cb{fill:var(--a);opacity:.5}
svg .cb.zero{fill:var(--line);opacity:1}
svg .cb.peak{fill:var(--acc);opacity:1}
svg .ax{fill:var(--mut);font-size:9px}
.clock svg .ax{font-size:14px}
.clock svg .ax.big{fill:var(--text);font-size:18px;font-weight:700}
svg .hand{stroke:var(--text);stroke-width:5;stroke-linecap:round}
svg .hub{fill:var(--acc);stroke:var(--text);stroke-width:2}
svg .mk.e{fill:var(--ok)}
svg .mk.l{fill:var(--pur)}
svg .mkt{fill:#0b1020;font-size:13px;font-weight:700}
.pace svg{width:100%;height:auto}
svg .grid{stroke:var(--line);stroke-width:1}
svg .pt{fill:var(--text);font-size:10px;font-weight:600}
svg .line{fill:none;stroke:var(--a);stroke-width:2.5;stroke-linejoin:round}
svg .bar{fill:#5aa9ff;fill-opacity:.38}
svg .ax.km{fill:#7db8ff;font-weight:600}
svg .kt{stroke:#7db8ff;stroke-width:1}
svg .dot{fill:var(--bg);stroke:var(--a);stroke-width:2.5}
.note{margin-top:4px;color:var(--mut);font-size:.75rem}
.note b{color:var(--text)}
.row.bot{grid-template-columns:2.2fr 1fr}
.pbs{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.mini{background:rgba(8,12,26,.55);border:1px solid var(--line);border-radius:10px;padding:8px 12px}
.goal{display:flex;gap:12px;align-items:center}
.goal .g{flex:1;text-align:center}
.goal .gk{font-size:2rem;font-weight:800;line-height:1.1;color:var(--a)}
.goal .mini{flex:1}
.top{display:flex;justify-content:flex-end;margin-bottom:-4px}
.lang{display:flex}
.lang button{background:var(--card);color:var(--mut);border:1px solid var(--line);padding:2px 12px;font:inherit;font-size:.72rem;cursor:pointer}
.lang button:first-child{border-radius:8px 0 0 8px}
.lang button:last-child{border-radius:0 8px 8px 0;border-left:0}
.lang button[aria-pressed=true]{background:var(--acc);border-color:var(--acc);color:#0b1020;font-weight:700}
.l-zh{display:none}
body.lang-zh .l-en{display:none}
body.lang-zh .l-zh{display:revert}
@media (max-width:720px){.row,.row.bot{grid-template-columns:1fr}.clock{flex-direction:column}.pbs{grid-template-columns:1fr}}
</style>
</head>
<body>
<main>

<div class="top"><div class="lang" role="group" aria-label="Language"><button type="button" data-l="en" aria-pressed="true">EN</button><button type="button" data-l="zh" aria-pressed="false">CN</button></div></div>

<div class="row">
  <div class="card hero c-orange">
    <div class="eyebrow">[[{{YEAR}} Year in Review||{{YEAR}} 年度跑步回顾]]</div>
    <div class="big">{{TOTAL_KM}}</div>
    <div class="unit">[[kilometers run||公里 · 累计跑量]]</div>
  </div>
  <div class="stats">
    <div class="card c-green"><div class="lbl">[[Days ran||跑步天数]]</div><div class="val">{{DAYS}}</div><div class="sub">[[{{START}} &ndash; {{END}}||{{START_ZH}} &ndash; {{END_ZH}}]]</div></div>
    <div class="card c-blue"><div class="lbl">[[Runs||跑步次数]]</div><div class="val">{{RUNS}}</div><div class="sub">[[{{OUTDOOR}} outdoor &middot; {{INDOOR}} indoor||{{OUTDOOR}} 次户外 &middot; {{INDOOR}} 次室内]]</div></div>
    <div class="card c-pink"><div class="lbl">[[Total time||总时长]]</div><div class="val">[[{{TOTAL_TIME}}||{{TOTAL_TIME_ZH}}]]</div><div class="sub">[[avg {{AVG_RUN_TIME}} per run||平均每次 {{AVG_RUN_TIME_ZH}}]]</div></div>
    <div class="card c-violet"><div class="lbl">[[Average pace||平均配速]]</div><div class="val">{{AVG_PACE}}</div><div class="sub">[[min/km||分钟/公里]]</div></div>
  </div>
</div>

<div class="row">
  <div class="card c-cyan">
    <h2>[[When you run||跑步时段]]</h2>
    <div class="clock">
      {{CLOCK_SVG}}
      <div class="legend">
        <div><div class="k"><span class="dotk" style="background:var(--ok)"></span>[[Earliest start||最早开跑]]</div><b>[[{{EARLY}}||{{EARLY_ZH}}]]</b></div>
        <div><div class="k"><span class="dotk" style="background:var(--pur)"></span>[[Latest start||最晚开跑]]</div><b>[[{{LATE}}||{{LATE_ZH}}]]</b></div>
        <div><div class="k"><span class="dotk" style="background:var(--acc)"></span>[[Peak hour||高峰时段]]</div><b>{{PEAK_HOUR}}</b></div>
        <div class="shares"><span><b>{{SHARE_AM}}</b> [[morning||早晨]]</span><span><b>{{SHARE_PM}}</b> [[afternoon||下午]]</span><span><b>{{SHARE_EVE}}</b> [[evening||晚上]]</span></div>
      </div>
    </div>
  </div>
  <div class="card pace c-orange">
    <h2>[[Pace (min/km) and distance (km) by month||每月配速(分钟/公里)与跑量(公里)]]</h2>
    {{PACE_SVG}}
    <p class="note">[[<b>{{FIRST_PACE}}</b> in {{FIRST_MONTH}} &rarr; <b>{{LAST_PACE}}</b> in {{LAST_MONTH}}. Best month: {{BEST_MONTH}} at <b>{{BEST_PACE}}</b>.||{{FIRST_MONTH_ZH}} <b>{{FIRST_PACE}}</b> &rarr; {{LAST_MONTH_ZH}} <b>{{LAST_PACE}}</b>。最佳月份:{{BEST_MONTH_ZH}},<b>{{BEST_PACE}}</b>。]]</p>
  </div>
</div>

<div class="row bot">
  <div class="card c-gold">
    <h2>[[Personal bests||个人最佳]]</h2>
    <div class="pbs">
{{PB_OUTDOOR}}
    </div>
  </div>
  <div class="card c-lime">
    <h2>[[{{NEXT_YEAR}} goal||{{NEXT_YEAR}} 年目标]]</h2>
    <div class="goal">
      <div class="g"><div class="gk">{{GOAL}}</div><div class="sub">[[kilometers||公里]]</div></div>
      <div class="mini"><div class="lbl">[[Per month||每月]]</div><div class="val">[[{{PER_MONTH}} km||{{PER_MONTH}} 公里]]</div><div class="sub">[[vs {{CUR_PER_MONTH}} in {{YEAR}}||{{YEAR}} 年为 {{CUR_PER_MONTH}}]]</div></div>
    </div>
  </div>
</div>

</main>
<script>
(function(){
  var btns = document.querySelectorAll('.lang button');
  function setLang(l){
    document.body.classList.toggle('lang-zh', l === 'zh');
    document.documentElement.lang = l === 'zh' ? 'zh-CN' : 'en';
    btns.forEach(function(b){ b.setAttribute('aria-pressed', b.dataset.l === l); });
  }
  btns.forEach(function(b){ b.onclick = function(){ setLang(b.dataset.l); }; });
})();
</script>
</body>
</html>
"""


def main():
    runs = load_runs()
    total_km = sum(r["km"] for r in runs)
    total_sec = sum(r["sec"] for r in runs)
    days = sorted({r["date"] for r in runs})
    avg_run = int(total_sec / len(runs))
    months_active = (days[-1].year - days[0].year) * 12 + days[-1].month - days[0].month + 1

    pace_svg, paces, months = pace_chart(runs)
    best_i = paces.index(min(paces))
    mname = lambda m: dt.date(m[0], m[1], 1).strftime("%B")

    vals = {
        "YEAR": str(YEAR),
        "NEXT_YEAR": str(YEAR + 1),
        "TOTAL_KM": f"{round_half_up(total_km, 1):,}",
        "DAYS": str(len(days)),
        "START": f"{days[0]:%b} {days[0].day}, {days[0].year}",
        "END": f"{days[-1]:%b} {days[-1].day}, {days[-1].year}",
        "START_ZH": f"{days[0].year}年{fmt_date_zh(days[0])}",
        "END_ZH": f"{days[-1].year}年{fmt_date_zh(days[-1])}",
        "RUNS": str(len(runs)),
        "OUTDOOR": str(sum(r["outdoor"] for r in runs)),
        "INDOOR": str(sum(not r["outdoor"] for r in runs)),
        "TOTAL_TIME": f"{int(total_sec) // 3600}h {int(total_sec) % 3600 // 60:02d}m",
        "TOTAL_TIME_ZH": f"{int(total_sec) // 3600}小时{int(total_sec) % 3600 // 60:02d}分",
        "AVG_RUN_TIME": f"{avg_run // 3600}h {avg_run % 3600 // 60:02d}m" if avg_run >= 3600 else f"{avg_run // 60} min",
        "AVG_RUN_TIME_ZH": f"{avg_run // 3600}小时{avg_run % 3600 // 60:02d}分" if avg_run >= 3600 else f"{avg_run // 60}分钟",
        "AVG_PACE": fmt_pace(total_sec / total_km),
        "PACE_SVG": pace_svg,
        "FIRST_PACE": fmt_pace(paces[0]),
        "FIRST_MONTH": mname(months[0]),
        "LAST_PACE": fmt_pace(paces[-1]),
        "LAST_MONTH": mname(months[-1]),
        "BEST_MONTH": mname(months[best_i]),
        "FIRST_MONTH_ZH": f"{months[0][1]}月",
        "LAST_MONTH_ZH": f"{months[-1][1]}月",
        "BEST_MONTH_ZH": f"{months[best_i][1]}月",
        "BEST_PACE": fmt_pace(paces[best_i]),
        "PB_OUTDOOR": outdoor_pbs(runs),
        "GOAL": f"{GOAL_NEXT_YEAR_KM:,}",
        "PER_MONTH": f"{GOAL_NEXT_YEAR_KM / 12:.0f}",
        "CUR_PER_MONTH": f"{total_km / months_active:.0f}",
    }
    vals.update(clock_chart(runs))
    html = re.sub(r"\[\[(.+?)\|\|(.+?)\]\]", lambda m: bi(m.group(1), m.group(2)), TEMPLATE)
    for k, v in vals.items():
        html = html.replace("{{" + k + "}}", v)
    assert "{{" not in html, "unreplaced placeholder"
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote {OUT_FILE}: {len(runs)} runs, {len(days)} days, {total_km:.2f} km")


if __name__ == "__main__":
    main()
