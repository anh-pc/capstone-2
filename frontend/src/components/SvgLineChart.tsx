import React from 'react';

interface Point {
  xLabel: string;
  value: number;
}

interface Props {
  title: string;
  points: Point[];
  color?: string;
  maxY?: number;
  height?: number;
}

export const SvgLineChart: React.FC<Props> = ({
  title,
  points,
  color = '#38bdf8',
  maxY = 1,
  height = 170,
}) => {
  if (!points.length) {
    return (
      <div style={{ color: '#94a3b8', fontSize: 12, padding: '18px 0' }}>
        Chưa có dữ liệu cho biểu đồ "{title}".
      </div>
    );
  }

  const width = 560;
  const padL = 38;
  const padR = 14;
  const padT = 22;
  const padB = 24;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const coords = points.map((pt, i) => {
    const x = padL + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
    const clamped = Math.max(0, Math.min(maxY, pt.value));
    const y = padT + plotH * (1 - clamped / maxY);
    return { x, y, pt };
  });

  const polyline = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      style={{ width: '100%', height: 'auto', display: 'block', background: '#0f172a', borderRadius: 6 }}
      role="img"
      aria-label={title}
    >
      <text x={padL} y={14} fill="#cbd5e1" fontSize="11" fontWeight="600">
        {title}
      </text>
      {[0, 0.5, 1].map((frac) => {
        const y = padT + plotH * (1 - frac);
        return (
          <g key={frac}>
            <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#1e293b" strokeWidth="1" />
            <text x={padL - 5} y={y + 3} fill="#94a3b8" fontSize="10" textAnchor="end">
              {(maxY * frac).toFixed(1)}
            </text>
          </g>
        );
      })}
      <polyline fill="none" stroke={color} strokeWidth="2.2" points={polyline} />
      {coords.map((c, idx) => (
        <circle key={idx} cx={c.x} cy={c.y} r="3" fill={color}>
          <title>{`${c.pt.xLabel}: ${c.pt.value.toFixed(3)}`}</title>
        </circle>
      ))}
    </svg>
  );
};
