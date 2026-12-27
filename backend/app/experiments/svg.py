from __future__ import annotations

import html
from typing import Any


def render_comparison_bar_svg(
    *,
    title: str,
    subtitle: str,
    groups: list[dict[str, Any]],
    metric_keys: list[tuple[str, str, str]],  # (key, label, color)
    width: int = 760,
    height: int = 360,
) -> str:
    """
    Generate a clean standalone SVG grouped bar chart for thesis figures and AC42 comparison export.
    """
    margin_l, margin_r, margin_t, margin_b = 64, 24, 68, 70
    plot_w = width - margin_l - margin_r
    plot_h = height - margin_t - margin_b

    n_groups = max(1, len(groups))
    n_bars = max(1, len(metric_keys))
    group_w = plot_w / n_groups
    bar_w = min(38.0, (group_w * 0.72) / n_bars)

    max_val = 1.0
    for g in groups:
        for k, _, _ in metric_keys:
            v = g.get(k)
            if isinstance(v, (int, float)) and v > max_val:
                max_val = float(v)

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#0f172a" rx="8"/>',
        f'<text x="{margin_l}" y="28" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="16" font-weight="700">{html.escape(title)}</text>',
        f'<text x="{margin_l}" y="48" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="12">{html.escape(subtitle)}</text>',
    ]

    # Grid lines
    for step in range(5):
        frac = step / 4.0
        y = margin_t + plot_h * (1.0 - frac)
        val_lbl = f"{max_val * frac:.2f}"
        lines.append(
            f'<line x1="{margin_l}" y1="{y:.1f}" x2="{width - margin_r}" y2="{y:.1f}" stroke="#1e293b" stroke-width="1"/>'
        )
        lines.append(
            f'<text x="{margin_l - 8}" y="{y + 4:.1f}" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" text-anchor="end">{val_lbl}</text>'
        )

    # Bars
    for gi, g in enumerate(groups):
        gx_center = margin_l + group_w * (gi + 0.5)
        start_x = gx_center - (bar_w * n_bars) / 2.0
        for bi, (key, _lbl, color) in enumerate(metric_keys):
            raw_v = g.get(key)
            val = float(raw_v) if isinstance(raw_v, (int, float)) else 0.0
            bh = (max(0.0, val) / max_val) * plot_h
            bx = start_x + bi * bar_w
            by = margin_t + plot_h - bh
            lines.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w - 3:.1f}" height="{max(1.0, bh):.1f}" fill="{color}" rx="3"/>'
            )
            lbl_txt = f"{val:.2f}" if raw_v is not None else "N/A"
            lines.append(
                f'<text x="{bx + (bar_w - 3)/2:.1f}" y="{by - 5:.1f}" fill="#e2e8f0" font-family="Segoe UI, Arial, sans-serif" font-size="10" text-anchor="middle">{lbl_txt}</text>'
            )
        label = str(g.get("label", f"G{gi+1}"))
        lines.append(
            f'<text x="{gx_center:.1f}" y="{margin_t + plot_h + 20}" fill="#e2e8f0" font-family="Segoe UI, Arial, sans-serif" font-size="12" text-anchor="middle">{html.escape(label)}</text>'
        )

    # Legend
    lx = margin_l
    ly = height - 18
    for _k, lbl, color in metric_keys:
        lines.append(f'<rect x="{lx}" y="{ly - 10}" width="12" height="12" fill="{color}" rx="2"/>')
        lines.append(
            f'<text x="{lx + 18}" y="{ly}" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="11">{html.escape(lbl)}</text>'
        )
        lx += 140

    lines.append("</svg>")
    return "\n".join(lines)


def render_pareto_scatter_svg(
    *,
    title: str,
    subtitle: str,
    points: list[dict[str, Any]],
    min_f1: float = 0.15,
    min_availability: float = 0.65,
    width: int = 780,
    height: int = 410,
) -> str:
    """Render F1 vs Availability validation Pareto scatter plot with unmodified AC20 gate region."""
    ml, mr, mt, mb = 72, 36, 68, 66
    pw = width - ml - mr
    ph = height - mt - mb

    def sx(f1: float | None) -> float:
        if f1 is None:
            return ml + 14.0
        return ml + max(0.0, min(1.0, float(f1))) * pw

    def sy(avail: float) -> float:
        return mt + (1.0 - max(0.0, min(1.0, float(avail)))) * ph

    gx = sx(min_f1)
    gy = sy(min_availability)
    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#0f172a" rx="8"/>',
        f'<text x="{ml}" y="28" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="16" font-weight="700">{html.escape(title)}</text>',
        f'<text x="{ml}" y="48" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="12">{html.escape(subtitle)}</text>',
        # Shaded AC20 feasible gate quadrant
        f'<rect x="{gx:.1f}" y="{mt}" width="{ml + pw - gx:.1f}" height="{gy - mt:.1f}" fill="#22c55e" fill-opacity="0.11"/>',
        f'<text x="{gx + 8:.1f}" y="{mt + 18}" fill="#4ade80" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="600">Vùng đạt cổng AC20 (F1 ≥ {min_f1:.2f}, Avail ≥ {min_availability:.2f})</text>',
    ]

    for step in range(6):
        val = step / 5.0
        yy = sy(val)
        xx = sx(val)
        lines.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml + pw}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1"/>')
        lines.append(f'<text x="{ml - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" text-anchor="end">{val:.2f}</text>')
        lines.append(f'<line x1="{xx:.1f}" y1="{mt}" x2="{xx:.1f}" y2="{mt + ph}" stroke="#1e293b" stroke-width="1"/>')
        lines.append(f'<text x="{xx:.1f}" y="{mt + ph + 18}" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" text-anchor="middle">{val:.2f}</text>')

    # Dashed AC20 threshold lines
    lines.append(f'<line x1="{gx:.1f}" y1="{mt}" x2="{gx:.1f}" y2="{mt + ph}" stroke="#f59e0b" stroke-width="1.5" stroke-dasharray="5,4"/>')
    lines.append(f'<line x1="{ml}" y1="{gy:.1f}" x2="{ml + pw}" y2="{gy:.1f}" stroke="#22c55e" stroke-width="1.5" stroke-dasharray="5,4"/>')
    lines.append(f'<text x="{ml + pw / 2:.1f}" y="{height - 14}" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="12" text-anchor="middle">F1 trên Validation (N/A đặt sát trục trái)</text>')
    lines.append(f'<text x="18" y="{mt + ph / 2:.1f}" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="12" text-anchor="middle" transform="rotate(-90 18 {mt + ph / 2:.1f})">Availability TB</text>')

    palette = ["#38bdf8", "#a855f7", "#f59e0b", "#4ade80", "#fb7185", "#2dd4bf", "#facc15", "#60a5fa"]
    for idx, pt in enumerate(points):
        color = str(pt.get("color") or palette[idx % len(palette)])
        cx = sx(pt.get("f1"))
        cy = sy(float(pt.get("availability", 0.0)))
        avail_std = pt.get("availability_std")
        if isinstance(avail_std, (int, float)) and avail_std > 0:
            y_top = sy(float(pt["availability"]) + float(avail_std))
            y_bot = sy(float(pt["availability"]) - float(avail_std))
            lines.append(f'<line x1="{cx:.1f}" y1="{y_top:.1f}" x2="{cx:.1f}" y2="{y_bot:.1f}" stroke="{color}" stroke-width="1.4" opacity="0.7"/>')
        lines.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" fill="{color}" stroke="#0f172a" stroke-width="1.5"/>')
        dy = -10 if idx % 2 == 0 else 16
        lbl = str(pt.get("label", f"P{idx + 1}"))
        lines.append(f'<text x="{cx + 8:.1f}" y="{cy + dy:.1f}" fill="#e2e8f0" font-family="Segoe UI, Arial, sans-serif" font-size="10.5">{html.escape(lbl)}</text>')

    lines.append("</svg>")
    return "\n".join(lines)


def render_threshold_curve_svg(
    *,
    title: str,
    subtitle: str,
    rows: list[dict[str, Any]],
    width: int = 760,
    height: int = 340,
) -> str:
    """Render WP3 memory threshold curve comparing retrieved, action_changed, and outcome_improved rates."""
    ml, mr, mt, mb = 64, 28, 66, 58
    pw = width - ml - mr
    ph = height - mt - mb
    ordered = sorted(rows, key=lambda r: float(r["min_similarity"]))
    xs_vals = [float(r["min_similarity"]) for r in ordered] or [0.6, 0.9]
    x_min, x_max = min(xs_vals), max(xs_vals)
    span = max(0.01, x_max - x_min)

    def sx(v: float) -> float:
        return ml + ((v - x_min) / span) * pw

    def sy(v: float) -> float:
        return mt + (1.0 - max(0.0, min(1.0, v))) * ph

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#0f172a" rx="8"/>',
        f'<text x="{ml}" y="28" fill="#f8fafc" font-family="Segoe UI, Arial, sans-serif" font-size="16" font-weight="700">{html.escape(title)}</text>',
        f'<text x="{ml}" y="48" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="12">{html.escape(subtitle)}</text>',
    ]
    for step in range(5):
        v = step / 4.0
        yy = sy(v)
        lines.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml + pw}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1"/>')
        lines.append(f'<text x="{ml - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-family="Segoe UI, Arial, sans-serif" font-size="11" text-anchor="end">{v:.2f}</text>')
    for xv in xs_vals:
        xx = sx(xv)
        lines.append(f'<text x="{xx:.1f}" y="{mt + ph + 18}" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="11" text-anchor="middle">{xv:.2f}</text>')

    series = [
        ("retrieved_rate", "Tỷ lệ truy xuất khớp (Retrieved)", "#38bdf8"),
        ("action_changed_rate", "Tỷ lệ đổi đề xuất cùng trạng thái", "#f59e0b"),
        ("outcome_improved_rate", "Tỷ lệ cải thiện kết quả episode", "#4ade80"),
    ]
    for key, _lbl, color in series:
        pts = [
            f"{sx(float(r['min_similarity'])):.1f},{sy(float(r.get(key) or 0.0)):.1f}"
            for r in ordered
        ]
        if len(pts) > 1:
            lines.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2.4"/>')
        for r in ordered:
            cx = sx(float(r["min_similarity"]))
            cy = sy(float(r.get(key) or 0.0))
            lines.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="{color}"/>')

    lx = ml
    ly = height - 14
    for _key, lbl, color in series:
        lines.append(f'<rect x="{lx}" y="{ly - 9}" width="11" height="11" fill="{color}" rx="2"/>')
        lines.append(f'<text x="{lx + 16}" y="{ly}" fill="#cbd5e1" font-family="Segoe UI, Arial, sans-serif" font-size="11">{html.escape(lbl)}</text>')
        lx += 220

    lines.append("</svg>")
    return "\n".join(lines)
