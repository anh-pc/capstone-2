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
