export interface LinePoint {
  label: string;
  value: number;
}

export interface FanPoint {
  xLabel: string;
  p10: number;
  p25: number;
  p50: number;
  p75: number;
  p90: number;
  baseline?: number;
}

function fmtCompact(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 1e9) return `${(v / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(v / 1e3).toFixed(1)}k`;
  return v.toFixed(abs >= 100 ? 0 : 2);
}

export function renderLineChartSvg(points: LinePoint[], currency = '$'): string {
  if (!points.length) {
    return '<div class="empty-state">No price history points to display.</div>';
  }
  const w = 680;
  const h = 210;
  const padL = 56;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  const vals = points.map((p) => p.value);
  let minV = Math.min(...vals);
  let maxV = Math.max(...vals);
  if (minV === maxV) {
    minV *= 0.98;
    maxV *= 1.02;
  }
  const padSpan = (maxV - minV) * 0.06;
  minV -= padSpan;
  maxV += padSpan;

  const xAt = (i: number) =>
    padL + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
  const yAt = (v: number) =>
    padT + innerH - ((v - minV) / (maxV - minV || 1)) * innerH;

  const lineCoords = points.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.value).toFixed(1)}`);
  const polyPath = `M ${lineCoords.join(' L ')}`;
  const areaPath = `${polyPath} L ${xAt(points.length - 1).toFixed(1)},${(padT + innerH).toFixed(1)} L ${xAt(0).toFixed(1)},${(padT + innerH).toFixed(1)} Z`;
  const isUp = points[points.length - 1].value >= points[0].value;
  const stroke = isUp ? '#16794f' : '#c93b3b';
  const fill = isUp ? 'rgba(22, 121, 79, 0.14)' : 'rgba(201, 59, 59, 0.14)';

  const gridTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const val = minV + t * (maxV - minV);
    const y = yAt(val).toFixed(1);
    return `
      <line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="currentColor" stroke-opacity="0.1" />
      <text x="${padL - 6}" y="${Number(y) + 3}" text-anchor="end" font-size="10" fill="currentColor" opacity="0.65">${currency}${fmtCompact(val)}</text>
    `;
  });

  const firstLbl = points[0].label;
  const midLbl = points[Math.floor(points.length / 2)].label;
  const lastLbl = points[points.length - 1].label;

  return `
    <svg class="chart-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="Price History Chart">
      ${gridTicks.join('')}
      <path d="${areaPath}" fill="${fill}" />
      <path d="${polyPath}" fill="none" stroke="${stroke}" stroke-width="2" />
      <text x="${padL}" y="${h - 6}" font-size="10" fill="currentColor" opacity="0.65">${firstLbl}</text>
      <text x="${(padL + innerW / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" fill="currentColor" opacity="0.65">${midLbl}</text>
      <text x="${w - padR}" y="${h - 6}" text-anchor="end" font-size="10" fill="currentColor" opacity="0.65">${lastLbl}</text>
    </svg>
  `;
}

export function renderFanChartSvg(points: FanPoint[], prefix = '$'): string {
  if (!points.length) {
    return '<div class="empty-state">Run a simulation to view percentile trajectories.</div>';
  }
  const w = 680;
  const h = 220;
  const padL = 60;
  const padR = 16;
  const padT = 14;
  const padB = 28;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  const allVals = points.flatMap((p) =>
    p.baseline !== undefined ? [p.p10, p.p90, p.baseline] : [p.p10, p.p90],
  );
  let minV = Math.min(...allVals);
  let maxV = Math.max(...allVals);
  if (minV === maxV) {
    minV *= 0.95;
    maxV *= 1.05;
  }

  const xAt = (i: number) =>
    padL + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW);
  const yAt = (v: number) =>
    padT + innerH - ((v - minV) / (maxV - minV || 1)) * innerH;

  const bandPath = (upperKey: 'p90' | 'p75', lowerKey: 'p10' | 'p25') => {
    const top = points.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p[upperKey]).toFixed(1)}`);
    const bot = [...points].reverse().map((p, ri) => {
      const i = points.length - 1 - ri;
      return `${xAt(i).toFixed(1)},${yAt(p[lowerKey]).toFixed(1)}`;
    });
    return `M ${top.join(' L ')} L ${bot.join(' L ')} Z`;
  };

  const medianPath = `M ${points.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.p50).toFixed(1)}`).join(' L ')}`;
  const basePoints = points.filter((p) => p.baseline !== undefined);
  const basePath =
    basePoints.length === points.length
      ? `<path d="M ${points.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.baseline ?? 0).toFixed(1)}`).join(' L ')}" fill="none" stroke="currentColor" stroke-opacity="0.45" stroke-dasharray="4 3" stroke-width="1.5" />`
      : '';

  const gridTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const val = minV + t * (maxV - minV);
    const y = yAt(val).toFixed(1);
    return `
      <line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="currentColor" stroke-opacity="0.1" />
      <text x="${padL - 6}" y="${Number(y) + 3}" text-anchor="end" font-size="10" fill="currentColor" opacity="0.65">${prefix}${fmtCompact(val)}</text>
    `;
  });

  const firstLbl = points[0].xLabel;
  const midLbl = points[Math.floor(points.length / 2)].xLabel;
  const lastLbl = points[points.length - 1].xLabel;

  return `
    <svg class="chart-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="Monte Carlo Percentile Fan Chart">
      ${gridTicks.join('')}
      <path d="${bandPath('p90', 'p10')}" fill="rgba(31, 111, 235, 0.14)" />
      <path d="${bandPath('p75', 'p25')}" fill="rgba(31, 111, 235, 0.24)" />
      ${basePath}
      <path d="${medianPath}" fill="none" stroke="#1f6feb" stroke-width="2.2" />
      <text x="${padL}" y="${h - 6}" font-size="10" fill="currentColor" opacity="0.65">${firstLbl}</text>
      <text x="${(padL + innerW / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="10" fill="currentColor" opacity="0.65">${midLbl}</text>
      <text x="${w - padR}" y="${h - 6}" text-anchor="end" font-size="10" fill="currentColor" opacity="0.65">${lastLbl}</text>
    </svg>
  `;
}
