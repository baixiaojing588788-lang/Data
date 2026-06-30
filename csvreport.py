#!/usr/bin/env python3
"""csvreport — 零依赖的 CSV 数据分析工具。

读取 CSV，自动推断列类型，计算统计指标，绘制内嵌 SVG 图表，
最终生成一个自包含的 HTML 报告（无需任何第三方库）。

用法:
    python3 csvreport.py data.csv
    python3 csvreport.py data.csv -o report.html --title "销售分析"
    python3 csvreport.py data.csv --delimiter ';' --encoding gbk
"""

from __future__ import annotations

import argparse
import csv
import html
import math
import os
import statistics
import sys
import webbrowser
from collections import Counter
from datetime import datetime

# --------------------------------------------------------------------------- #
# 配色
# --------------------------------------------------------------------------- #
PRIMARY = "#4f46e5"
PRIMARY_SOFT = "#c7d2fe"
ACCENT = "#0ea5e9"
GRID = "#e5e7eb"
AXIS = "#9ca3af"
TEXT = "#374151"
PALETTE = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444",
           "#8b5cf6", "#ec4899", "#14b8a6", "#f97316", "#64748b"]

_DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%d/%m/%Y", "%m/%d/%Y",
    "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
    "%Y-%m", "%Y年%m月%d日",
)

# --------------------------------------------------------------------------- #
# 类型推断与解析
# --------------------------------------------------------------------------- #


def parse_number(raw):
    """尝试把字符串解析为 float；失败返回 None。容忍千分位逗号与百分号。"""
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    s = s.replace(",", "")
    pct = s.endswith("%")
    if pct:
        s = s[:-1]
    if s.startswith(("$", "¥", "￥", "€", "£")):
        s = s[1:]
    try:
        val = float(s)
    except ValueError:
        return None
    return val / 100.0 if pct else val


def parse_date(raw):
    """尝试把字符串解析为 datetime；失败返回 None。"""
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def infer_type(values):
    """根据非空样本推断列类型: 'numeric' | 'datetime' | 'categorical'。"""
    non_empty = [v for v in values if v is not None and v.strip() != ""]
    if not non_empty:
        return "empty"
    sample = non_empty[:500]
    num_hits = sum(parse_number(v) is not None for v in sample)
    if num_hits / len(sample) >= 0.85:
        return "numeric"
    date_hits = sum(parse_date(v) is not None for v in sample)
    if date_hits / len(sample) >= 0.85:
        return "datetime"
    return "categorical"


# --------------------------------------------------------------------------- #
# 统计
# --------------------------------------------------------------------------- #


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def numeric_stats(nums):
    nums = [n for n in nums if n is not None]
    if not nums:
        return None
    s = sorted(nums)
    return {
        "count": len(s),
        "mean": statistics.fmean(s),
        "std": statistics.pstdev(s) if len(s) > 1 else 0.0,
        "min": s[0],
        "q1": _quantile(s, 0.25),
        "median": _quantile(s, 0.5),
        "q3": _quantile(s, 0.75),
        "max": s[-1],
        "sum": sum(s),
    }


def fmt_num(x):
    if x is None:
        return "—"
    if isinstance(x, float):
        if x != x:  # NaN
            return "—"
        if abs(x) >= 1e6 or (x != 0 and abs(x) < 1e-3):
            return f"{x:.3e}"
        if x == int(x):
            return f"{int(x):,}"
        return f"{x:,.3f}".rstrip("0").rstrip(".")
    return f"{x:,}"


def pearson(xs, ys):
    pairs = [(a, b) for a, b in zip(xs, ys) if a is not None and b is not None]
    if len(pairs) < 2:
        return None
    ax = statistics.fmean(p[0] for p in pairs)
    ay = statistics.fmean(p[1] for p in pairs)
    num = sum((a - ax) * (b - ay) for a, b in pairs)
    dx = math.sqrt(sum((a - ax) ** 2 for a, b in pairs))
    dy = math.sqrt(sum((b - ay) ** 2 for a, b in pairs))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


# --------------------------------------------------------------------------- #
# SVG 图表
# --------------------------------------------------------------------------- #


def _esc(t):
    return html.escape(str(t), quote=True)


def _svg_open(w, h):
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" '
            f'preserveAspectRatio="xMidYMid meet" '
            f'font-family="inherit" role="img">')


def _svg_empty(w, h, msg="无数据"):
    return (_svg_open(w, h) +
            f'<text x="{w/2}" y="{h/2}" text-anchor="middle" '
            f'fill="{AXIS}" font-size="13">{_esc(msg)}</text></svg>')


def svg_histogram(values, *, width=480, height=260, bins=None, color=PRIMARY):
    """数值列直方图。"""
    vals = [v for v in values if v is not None]
    if not vals:
        return _svg_empty(width, height)

    lo, hi = min(vals), max(vals)
    ml, mr, mt, mb = 46, 14, 14, 36
    pw, ph = width - ml - mr, height - mt - mb

    if lo == hi:  # 所有值相同
        parts = [_svg_open(width, height)]
        parts.append(f'<rect x="{ml + pw/2 - 30}" y="{mt}" width="60" '
                     f'height="{ph}" fill="{color}" rx="3"/>')
        parts.append(f'<text x="{ml + pw/2}" y="{height - 12}" '
                     f'text-anchor="middle" fill="{TEXT}" font-size="11">'
                     f'{_esc(fmt_num(lo))}</text>')
        parts.append("</svg>")
        return "".join(parts)

    n = len(vals)
    if bins is None:
        bins = max(5, min(30, int(math.sqrt(n)) or 1))
    bin_w = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        idx = int((v - lo) / bin_w)
        if idx >= bins:
            idx = bins - 1
        counts[idx] += 1
    cmax = max(counts) or 1

    parts = [_svg_open(width, height)]
    # y 轴网格 + 刻度
    for i in range(5):
        gy = mt + ph * i / 4
        val = cmax * (4 - i) / 4
        parts.append(f'<line x1="{ml}" y1="{gy:.1f}" x2="{ml + pw}" '
                     f'y2="{gy:.1f}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 6}" y="{gy + 3:.1f}" text-anchor="end" '
                     f'fill="{AXIS}" font-size="10">{int(round(val))}</text>')
    # 柱子
    bw = pw / bins
    for i, c in enumerate(counts):
        bh = ph * c / cmax
        x = ml + i * bw
        y = mt + ph - bh
        parts.append(f'<rect x="{x + 1:.1f}" y="{y:.1f}" '
                     f'width="{bw - 2:.1f}" height="{bh:.1f}" '
                     f'fill="{color}" rx="2"><title>'
                     f'[{fmt_num(lo + i*bin_w)}, {fmt_num(lo + (i+1)*bin_w)}) '
                     f'计数 {c}</title></rect>')
    # x 轴端点标签
    parts.append(f'<text x="{ml}" y="{height - 10}" fill="{AXIS}" '
                 f'font-size="10">{_esc(fmt_num(lo))}</text>')
    parts.append(f'<text x="{ml + pw}" y="{height - 10}" text-anchor="end" '
                 f'fill="{AXIS}" font-size="10">{_esc(fmt_num(hi))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_barh(pairs, *, width=480, row_h=26):
    """分类列水平条形图。pairs = [(label, count), ...]，已按计数排序。"""
    if not pairs:
        return _svg_empty(width, 120)
    ml, mr, mt, mb = 130, 50, 8, 8
    height = mt + mb + row_h * len(pairs)
    pw = width - ml - mr
    cmax = max(c for _, c in pairs) or 1

    parts = [_svg_open(width, height)]
    for i, (label, c) in enumerate(pairs):
        y = mt + i * row_h
        bw = pw * c / cmax
        color = PALETTE[i % len(PALETTE)]
        lbl = label if len(label) <= 18 else label[:17] + "…"
        parts.append(f'<text x="{ml - 8}" y="{y + row_h/2 + 4:.1f}" '
                     f'text-anchor="end" fill="{TEXT}" font-size="11">'
                     f'{_esc(lbl)}</text>')
        parts.append(f'<rect x="{ml}" y="{y + 3:.1f}" width="{max(bw,1):.1f}" '
                     f'height="{row_h - 8}" fill="{color}" rx="3">'
                     f'<title>{_esc(label)}: {c}</title></rect>')
        parts.append(f'<text x="{ml + bw + 6:.1f}" y="{y + row_h/2 + 4:.1f}" '
                     f'fill="{AXIS}" font-size="11">{c}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_timeline(dates, *, width=480, height=240, color=ACCENT):
    """时间列：按出现顺序的计数折线（按日聚合）。"""
    ds = [d for d in dates if d is not None]
    if not ds:
        return _svg_empty(width, height)
    buckets = Counter(d.date() for d in ds)
    keys = sorted(buckets)
    pts = [(k, buckets[k]) for k in keys]
    if len(pts) == 1:
        return svg_barh([(str(pts[0][0]), pts[0][1])], width=width)

    ml, mr, mt, mb = 46, 14, 14, 40
    pw, ph = width - ml - mr, height - mt - mb
    cmax = max(c for _, c in pts) or 1
    t0 = pts[0][0].toordinal()
    span = (pts[-1][0].toordinal() - t0) or 1

    def px(d):
        return ml + pw * (d.toordinal() - t0) / span

    def py(c):
        return mt + ph - ph * c / cmax

    parts = [_svg_open(width, height)]
    for i in range(5):
        gy = mt + ph * i / 4
        val = cmax * (4 - i) / 4
        parts.append(f'<line x1="{ml}" y1="{gy:.1f}" x2="{ml+pw}" '
                     f'y2="{gy:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text x="{ml-6}" y="{gy+3:.1f}" text-anchor="end" '
                     f'fill="{AXIS}" font-size="10">{int(round(val))}</text>')
    poly = " ".join(f"{px(d):.1f},{py(c):.1f}" for d, c in pts)
    parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" '
                 f'stroke-width="2" stroke-linejoin="round"/>')
    for d, c in pts:
        parts.append(f'<circle cx="{px(d):.1f}" cy="{py(c):.1f}" r="2.5" '
                     f'fill="{color}"><title>{d}: {c}</title></circle>')
    parts.append(f'<text x="{ml}" y="{height-10}" fill="{AXIS}" '
                 f'font-size="10">{pts[0][0]}</text>')
    parts.append(f'<text x="{ml+pw}" y="{height-10}" text-anchor="end" '
                 f'fill="{AXIS}" font-size="10">{pts[-1][0]}</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_corr_heatmap(names, matrix, *, cell=54):
    """相关系数热力图。matrix[i][j] in [-1,1] or None。"""
    n = len(names)
    ml, mt = 90, 90
    width = ml + cell * n + 14
    height = mt + cell * n + 14
    parts = [_svg_open(width, height)]

    def color(v):
        if v is None:
            return "#f3f4f6"
        # 红(负)→白(0)→蓝(正)
        if v >= 0:
            t = v
            r = int(255 - 175 * t); g = int(255 - 175 * t); b = 255
        else:
            t = -v
            r = 255; g = int(255 - 175 * t); b = int(255 - 175 * t)
        return f"rgb({r},{g},{b})"

    for j, name in enumerate(names):
        x = ml + j * cell + cell / 2
        lbl = name if len(name) <= 10 else name[:9] + "…"
        parts.append(f'<text x="{x}" y="{mt-8}" text-anchor="end" '
                     f'fill="{TEXT}" font-size="10" '
                     f'transform="rotate(-45 {x} {mt-8})">{_esc(lbl)}</text>')
    for i, name in enumerate(names):
        y = mt + i * cell + cell / 2
        lbl = name if len(name) <= 12 else name[:11] + "…"
        parts.append(f'<text x="{ml-8}" y="{y+4}" text-anchor="end" '
                     f'fill="{TEXT}" font-size="10">{_esc(lbl)}</text>')
        for j in range(n):
            v = matrix[i][j]
            x = ml + j * cell
            yc = mt + i * cell
            parts.append(f'<rect x="{x}" y="{yc}" width="{cell-2}" '
                         f'height="{cell-2}" fill="{color(v)}" rx="3">'
                         f'<title>{_esc(name)} × {_esc(names[j])}: '
                         f'{"—" if v is None else f"{v:.2f}"}</title></rect>')
            txt = "—" if v is None else f"{v:.2f}"
            tc = "#1f2937" if (v is None or abs(v) < 0.6) else "#fff"
            parts.append(f'<text x="{x + (cell-2)/2}" y="{yc + (cell-2)/2 + 4}"'
                         f' text-anchor="middle" fill="{tc}" font-size="10">'
                         f'{txt}</text>')
    parts.append("</svg>")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# 数据加载
# --------------------------------------------------------------------------- #


def load_csv(path, delimiter, encoding):
    with open(path, "r", encoding=encoding, newline="") as f:
        sample = f.read(8192)
        f.seek(0)
        if delimiter is None:
            try:
                delimiter = csv.Sniffer().sniff(sample, ",;\t|").delimiter
            except csv.Error:
                delimiter = ","
        reader = csv.reader(f, delimiter=delimiter)
        rows = list(reader)
    if not rows:
        raise ValueError("CSV 文件为空。")
    header = rows[0]
    # 去重表头
    seen = {}
    clean_header = []
    for h in header:
        h = h.strip() or "col"
        if h in seen:
            seen[h] += 1
            h = f"{h}_{seen[h]}"
        else:
            seen[h] = 0
        clean_header.append(h)
    data = rows[1:]
    columns = {name: [] for name in clean_header}
    ncol = len(clean_header)
    for row in data:
        for i in range(ncol):
            columns[clean_header[i]].append(row[i] if i < len(row) else None)
    return clean_header, data, columns, delimiter


# --------------------------------------------------------------------------- #
# 报告构建
# --------------------------------------------------------------------------- #


def build_report(path, header, data, columns, delimiter, title):
    n_rows = len(data)
    n_cols = len(header)

    col_meta = {}
    total_missing = 0
    for name in header:
        raw = columns[name]
        missing = sum(1 for v in raw if v is None or v.strip() == "")
        total_missing += missing
        ctype = infer_type(raw)
        col_meta[name] = {"type": ctype, "missing": missing, "raw": raw}

    # ---- 概览卡片 ----
    type_counts = Counter(m["type"] for m in col_meta.values())
    cells = n_rows * n_cols
    miss_pct = (total_missing / cells * 100) if cells else 0
    cards = [
        ("数据行数", f"{n_rows:,}"),
        ("字段数量", f"{n_cols:,}"),
        ("缺失单元格", f"{total_missing:,} ({miss_pct:.1f}%)"),
        ("数值字段", str(type_counts.get("numeric", 0))),
        ("分类字段", str(type_counts.get("categorical", 0))),
        ("时间字段", str(type_counts.get("datetime", 0))),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="card-val">{_esc(v)}</div>'
        f'<div class="card-lbl">{_esc(k)}</div></div>'
        for k, v in cards
    )

    # ---- 各列分析 ----
    sections = []
    numeric_cols = {}
    for name in header:
        meta = col_meta[name]
        ctype = meta["type"]
        raw = meta["raw"]
        miss = meta["missing"]
        miss_badge = (f'<span class="badge warn">缺失 {miss}</span>'
                      if miss else "")
        type_label = {"numeric": "数值", "categorical": "分类",
                      "datetime": "时间", "empty": "空"}[ctype]

        body = ""
        if ctype == "numeric":
            nums = [parse_number(v) for v in raw]
            numeric_cols[name] = nums
            st = numeric_stats(nums)
            chart = svg_histogram(nums)
            if st:
                stat_rows = [
                    ("计数", fmt_num(st["count"])), ("均值", fmt_num(st["mean"])),
                    ("标准差", fmt_num(st["std"])), ("最小值", fmt_num(st["min"])),
                    ("Q1", fmt_num(st["q1"])), ("中位数", fmt_num(st["median"])),
                    ("Q3", fmt_num(st["q3"])), ("最大值", fmt_num(st["max"])),
                    ("总和", fmt_num(st["sum"])),
                ]
                stats_html = "".join(
                    f'<div class="stat"><span>{_esc(k)}</span>'
                    f'<b>{_esc(v)}</b></div>' for k, v in stat_rows)
                body = (f'<div class="col-grid">'
                        f'<div class="chart">{chart}</div>'
                        f'<div class="stats">{stats_html}</div></div>')
            else:
                body = '<p class="muted">无有效数值。</p>'

        elif ctype == "datetime":
            dts = [parse_date(v) for v in raw]
            valid = [d for d in dts if d]
            chart = svg_timeline(dts)
            info = ""
            if valid:
                info = (f'<div class="stats">'
                        f'<div class="stat"><span>最早</span><b>'
                        f'{valid[0] if False else min(valid).date()}</b></div>'
                        f'<div class="stat"><span>最晚</span><b>'
                        f'{max(valid).date()}</b></div>'
                        f'<div class="stat"><span>有效值</span><b>'
                        f'{len(valid)}</b></div></div>')
            body = (f'<div class="col-grid">'
                    f'<div class="chart">{chart}</div>{info}</div>')

        else:  # categorical / empty
            vals = [v.strip() for v in raw if v is not None and v.strip() != ""]
            counter = Counter(vals)
            uniq = len(counter)
            top = counter.most_common(10)
            other = sum(counter.values()) - sum(c for _, c in top)
            pairs = list(top)
            if other > 0:
                pairs.append(("(其他)", other))
            chart = svg_barh(pairs)
            info = (f'<div class="stats">'
                    f'<div class="stat"><span>唯一值</span><b>{uniq}</b></div>'
                    f'<div class="stat"><span>非空数</span><b>'
                    f'{len(vals)}</b></div></div>')
            body = (f'<div class="col-grid">'
                    f'<div class="chart wide">{chart}</div>{info}</div>')

        sections.append(
            f'<section class="col-card"><div class="col-head">'
            f'<h3>{_esc(name)}</h3>'
            f'<span class="badge type-{ctype}">{type_label}</span>'
            f'{miss_badge}</div>{body}</section>'
        )

    # ---- 相关性热力图 ----
    corr_html = ""
    num_names = list(numeric_cols.keys())
    if len(num_names) >= 2:
        mat = []
        for a in num_names:
            row = []
            for b in num_names:
                row.append(1.0 if a == b
                           else pearson(numeric_cols[a], numeric_cols[b]))
            mat.append(row)
        corr_html = (
            '<section class="block"><h2>数值字段相关性</h2>'
            '<p class="muted">Pearson 相关系数：蓝色为正相关，红色为负相关。</p>'
            f'<div class="heatmap">{svg_corr_heatmap(num_names, mat)}</div>'
            '</section>'
        )

    # ---- 数据预览 ----
    preview_rows = data[:20]
    thead = "".join(f"<th>{_esc(h)}</th>" for h in header)
    tbody = ""
    for r in preview_rows:
        tds = "".join(
            f"<td>{_esc(r[i]) if i < len(r) and r[i] is not None else ''}</td>"
            for i in range(n_cols))
        tbody += f"<tr>{tds}</tr>"
    preview_note = (f'<p class="muted">显示前 {len(preview_rows)} 行，'
                    f'共 {n_rows:,} 行。</p>') if n_rows > 20 else ""

    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    src = os.path.basename(path)

    return HTML_TEMPLATE.format(
        title=_esc(title),
        src=_esc(src),
        delimiter=_esc(repr(delimiter)),
        generated=_esc(generated),
        cards=cards_html,
        sections="".join(sections),
        corr=corr_html,
        thead=thead,
        tbody=tbody,
        preview_note=preview_note,
    )


# --------------------------------------------------------------------------- #
# HTML 模板
# --------------------------------------------------------------------------- #

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  :root {{ --primary:#4f46e5; --text:#374151; --muted:#9ca3af;
           --bg:#f8fafc; --card:#ffffff; --border:#e5e7eb; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",
    "Microsoft YaHei",Roboto,Helvetica,Arial,sans-serif; line-height:1.5; }}
  header {{ background:linear-gradient(135deg,#4f46e5,#0ea5e9); color:#fff;
    padding:32px 24px; }}
  header h1 {{ margin:0 0 6px; font-size:24px; }}
  header .meta {{ font-size:13px; opacity:.9; }}
  .wrap {{ max-width:1080px; margin:0 auto; padding:24px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
    gap:14px; margin-bottom:28px; }}
  .card {{ background:var(--card); border:1px solid var(--border);
    border-radius:12px; padding:18px; text-align:center;
    box-shadow:0 1px 2px rgba(0,0,0,.04); }}
  .card-val {{ font-size:24px; font-weight:700; color:var(--primary); }}
  .card-lbl {{ font-size:12px; color:var(--muted); margin-top:4px; }}
  h2 {{ font-size:18px; margin:28px 0 14px; padding-bottom:8px;
    border-bottom:2px solid var(--border); }}
  .col-card {{ background:var(--card); border:1px solid var(--border);
    border-radius:12px; padding:18px 20px; margin-bottom:16px;
    box-shadow:0 1px 2px rgba(0,0,0,.04); }}
  .col-head {{ display:flex; align-items:center; gap:10px; margin-bottom:12px; }}
  .col-head h3 {{ margin:0; font-size:16px; }}
  .badge {{ font-size:11px; padding:2px 9px; border-radius:20px; font-weight:600; }}
  .type-numeric {{ background:#dbeafe; color:#1e40af; }}
  .type-categorical {{ background:#dcfce7; color:#166534; }}
  .type-datetime {{ background:#fef3c7; color:#92400e; }}
  .type-empty {{ background:#f3f4f6; color:#6b7280; }}
  .badge.warn {{ background:#fee2e2; color:#991b1b; }}
  .col-grid {{ display:grid; grid-template-columns:1fr 220px; gap:20px;
    align-items:start; }}
  .chart.wide ~ .stats {{ }}
  .stats {{ display:flex; flex-direction:column; gap:6px; }}
  .stat {{ display:flex; justify-content:space-between; font-size:13px;
    padding:5px 10px; background:var(--bg); border-radius:6px; }}
  .stat span {{ color:var(--muted); }}
  .stat b {{ font-variant-numeric:tabular-nums; }}
  .block {{ background:var(--card); border:1px solid var(--border);
    border-radius:12px; padding:18px 20px; margin-bottom:16px; }}
  .heatmap {{ overflow-x:auto; }}
  .muted {{ color:var(--muted); font-size:13px; }}
  .table-wrap {{ overflow-x:auto; border:1px solid var(--border);
    border-radius:12px; background:var(--card); }}
  table {{ border-collapse:collapse; width:100%; font-size:13px; }}
  th,td {{ padding:8px 12px; text-align:left; border-bottom:1px solid var(--border);
    white-space:nowrap; }}
  th {{ background:#f1f5f9; font-weight:600; position:sticky; top:0; }}
  tbody tr:hover {{ background:#f8fafc; }}
  footer {{ text-align:center; color:var(--muted); font-size:12px;
    padding:24px; }}
  @media (max-width:680px) {{ .col-grid {{ grid-template-columns:1fr; }} }}
</style>
</head>
<body>
<header>
  <h1>{title}</h1>
  <div class="meta">数据源: {src} &nbsp;·&nbsp; 分隔符: {delimiter}
    &nbsp;·&nbsp; 生成于 {generated}</div>
</header>
<div class="wrap">
  <div class="cards">{cards}</div>
  <h2>字段分析</h2>
  {sections}
  {corr}
  <h2>数据预览</h2>
  {preview_note}
  <div class="table-wrap"><table>
    <thead><tr>{thead}</tr></thead>
    <tbody>{tbody}</tbody>
  </table></div>
</div>
<footer>由 csvreport.py 生成 · 零依赖 Python 工具</footer>
</body>
</html>"""


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="csvreport",
        description="读取 CSV，生成统计图表和 HTML 报告（零依赖）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例:\n"
               "  python3 csvreport.py data.csv\n"
               "  python3 csvreport.py data.csv -o out.html --title 销售分析\n"
               "  python3 csvreport.py data.csv -d ';' -e gbk --open",
    )
    p.add_argument("csv", help="输入 CSV 文件路径")
    p.add_argument("-o", "--output", help="输出 HTML 路径（默认 <输入名>.html）")
    p.add_argument("-t", "--title", help="报告标题（默认用文件名）")
    p.add_argument("-d", "--delimiter", default=None,
                   help="字段分隔符（默认自动探测）")
    p.add_argument("-e", "--encoding", default="utf-8-sig",
                   help="文件编码（默认 utf-8-sig，可设 gbk 等）")
    p.add_argument("--open", action="store_true", help="生成后用浏览器打开")
    args = p.parse_args(argv)

    if not os.path.isfile(args.csv):
        p.error(f"找不到文件: {args.csv}")

    output = args.output or (os.path.splitext(args.csv)[0] + ".html")
    title = args.title or f"{os.path.basename(args.csv)} 数据报告"

    try:
        header, data, columns, delim = load_csv(
            args.csv, args.delimiter, args.encoding)
    except UnicodeDecodeError:
        p.error(f"无法以编码 {args.encoding} 读取，尝试 --encoding gbk 或 latin-1")
    except ValueError as e:
        p.error(str(e))

    print(f"✓ 已读取 {len(data):,} 行 × {len(header)} 列")
    report = build_report(args.csv, header, data, columns, delim, title)

    with open(output, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"✓ 报告已生成: {output}")

    if args.open:
        webbrowser.open("file://" + os.path.abspath(output))

    return 0


if __name__ == "__main__":
    sys.exit(main())
