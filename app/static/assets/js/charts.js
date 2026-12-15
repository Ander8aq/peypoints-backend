/* ==========================================================================
   PeyPoints 2.0 — Dark Fintech Minimalist SVG Charts & Progress Rings
   ========================================================================== */

(function (global) {
  let uid = 0;

  function smoothPath(points) {
    if (!points.length) return "";
    if (points.length === 1) return `M ${points[0].x} ${points[0].y}`;
    let d = `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)}`;
    for (let i = 0; i < points.length - 1; i++) {
      const p0 = points[i === 0 ? i : i - 1];
      const p1 = points[i];
      const p2 = points[i + 1];
      const p3 = points[i + 2 < points.length ? i + 2 : i + 1];
      const cp1x = p1.x + (p2.x - p0.x) / 6;
      const cp1y = p1.y + (p2.y - p0.y) / 6;
      const cp2x = p2.x - (p3.x - p1.x) / 6;
      const cp2y = p2.y - (p3.y - p1.y) / 6;
      d += ` C ${cp1x.toFixed(2)} ${cp1y.toFixed(2)}, ${cp2x.toFixed(2)} ${cp2y.toFixed(2)}, ${p2.x.toFixed(2)} ${p2.y.toFixed(2)}`;
    }
    return d;
  }

  function renderAreaLineChart(container, series, options = {}) {
    if (!container) return;
    const {
      color = "#FFBE3B",
      formatY = (v) => `$${v.toLocaleString("es-MX", { maximumFractionDigits: 0 })}`,
      formatTooltip = (d) => `${d.label}: ${formatY(d.value)}`,
    } = options;

    if (!series || !series.length) {
      container.innerHTML = `<div class="empty-state" style="padding:36px 14px;">
        <div class="empty-state-icon">${PeyIcons.icon("trending-up", 20)}</div>
        <div class="empty-state-title">Sin operaciones confirmadas</div>
        <div class="empty-state-desc">Cuando se confirmen cobros CoDi en este periodo, la curva aparecerá aquí automáticamente.</div>
      </div>`;
      return;
    }

    if (series.length === 1) {
      const only = series[0];
      container.innerHTML = `
        <div style="border:1px dashed rgba(255, 220, 168,0.22);border-radius:14px;padding:22px 20px;background:rgba(15, 11, 26,0.6);display:flex;flex-direction:column;gap:14px;">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
            <div style="display:flex;align-items:center;gap:10px;">
              <span style="width:10px;height:10px;border-radius:50%;background:${color};box-shadow:0 0 12px ${color};"></span>
              <div>
                <div style="font-size:12px;color:#B5A8CC;font-weight:500;">Único punto registrado (${PeyUI.escapeHtml(only.label)})</div>
                <div class="tabular-nums" style="font-size:1.35rem;font-weight:700;color:#FAF7F2;">${PeyUI.escapeHtml(formatY(only.value))}</div>
              </div>
            </div>
            <span class="badge badge-turquoise">Serie en construcción</span>
          </div>
          <div style="height:6px;background:rgba(255, 220, 168,0.14);border-radius:999px;overflow:hidden;">
            <div style="width:100%;height:100%;background:${color};opacity:0.45;border-radius:999px;"></div>
          </div>
          <div style="font-size:12.5px;color:#B5A8CC;">
            Se requieren al menos 2 registros en distintos momentos para trazar una línea temporal real sin interpolaciones artificiales.
          </div>
        </div>
      `;
      return;
    }

    const data = series;
    const w = 640;
    const h = 228;
    const m = { top: 18, right: 18, bottom: 32, left: 56 };
    const cw = w - m.left - m.right;
    const ch = h - m.top - m.bottom;

    const maxVal = Math.max(...data.map((d) => d.value), 1);
    const niceMax = maxVal <= 10 ? Math.ceil(maxVal * 1.2) : Math.ceil((maxVal * 1.15) / 10) * 10;

    const pts = data.map((d, i) => ({
      x: m.left + (i / Math.max(1, data.length - 1)) * cw,
      y: m.top + ch - (d.value / niceMax) * ch,
      ...d,
    }));

    const lineD = smoothPath(pts);
    const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(2)} ${m.top + ch} L ${pts[0].x.toFixed(2)} ${m.top + ch} Z`;
    const gradId = `area-${++uid}`;
    const glowId = `glow-${uid}`;

    const ticks = [0, 0.25, 0.5, 0.75, 1];
    const gridLines = ticks
      .map((t) => {
        const y = m.top + ch - t * ch;
        const val = niceMax * t;
        return `
          <line x1="${m.left}" y1="${y.toFixed(1)}" x2="${w - m.right}" y2="${y.toFixed(1)}" stroke="rgba(255, 220, 168,0.11)" stroke-width="1" stroke-dasharray="${t === 0 ? "none" : "3 3"}"/>
          <text x="${m.left - 10}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#B5A8CC" font-size="11" font-family="Inter, sans-serif">${formatY(val)}</text>
        `;
      })
      .join("");

    const labelStep = Math.max(1, Math.ceil(pts.length / 7));
    const xLabels = pts
      .map((p, idx) => {
        if (idx % labelStep !== 0 && idx !== pts.length - 1) return "";
        return `<text x="${p.x.toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#B5A8CC" font-size="11" font-family="Inter, sans-serif">${p.label}</text>`;
      })
      .join("");

    const dots = pts
      .map(
        (p, idx) => `
        <g class="chart-point" data-idx="${idx}" style="cursor:pointer;">
          <line class="chart-guide" x1="${p.x.toFixed(1)}" y1="${m.top}" x2="${p.x.toFixed(1)}" y2="${m.top + ch}" stroke="${color}" stroke-opacity="0" stroke-width="1.2" stroke-dasharray="3 3"/>
          <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="14" fill="transparent"/>
          <circle class="chart-dot-halo" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="8" fill="${color}" fill-opacity="0.16"/>
          <circle class="chart-dot" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.2" fill="#0F0B1A" stroke="${color}" stroke-width="2.5"/>
        </g>`
      )
      .join("");

    container.innerHTML = `
      <div class="chart-wrap" style="position:relative;">
        <svg viewBox="0 0 ${w} ${h}" width="100%" style="display:block;overflow:visible;">
          <defs>
            <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${color}" stop-opacity="0.34"/>
              <stop offset="65%" stop-color="${color}" stop-opacity="0.09"/>
              <stop offset="100%" stop-color="${color}" stop-opacity="0.0"/>
            </linearGradient>
            <filter id="${glowId}" x="-20%" y="-20%" width="140%" height="140%">
              <feGaussianBlur stdDeviation="3" result="blur"/>
              <feMerge>
                <feMergeNode in="blur"/>
                <feMergeNode in="SourceGraphic"/>
              </feMerge>
            </filter>
          </defs>
          ${gridLines}
          ${xLabels}
          <path class="chart-area-fade" d="${areaD}" fill="url(#${gradId})"/>
          <path class="chart-line-draw" d="${lineD}" fill="none" stroke="${color}" stroke-width="2.8" stroke-linecap="round" filter="url(#${glowId})"/>
          ${dots}
        </svg>
        <div class="chart-tooltip" style="display:none;position:absolute;pointer-events:none;background:#231A3D;border:1px solid rgba(255, 190, 59,0.45);color:#FAF7F2;padding:7px 11px;border-radius:10px;font-size:12px;font-weight:600;box-shadow:0 12px 28px rgba(8, 5, 16,0.55);transform:translate(-50%,-122%);white-space:nowrap;z-index:10;"></div>
      </div>
    `;

    const tooltip = container.querySelector(".chart-tooltip");
    const svg = container.querySelector("svg");
    container.querySelectorAll(".chart-point").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const idx = Number(el.dataset.idx);
        const pt = pts[idx];
        const rect = svg.getBoundingClientRect();
        el.querySelector(".chart-guide")?.setAttribute("stroke-opacity", "0.55");
        el.querySelector(".chart-dot")?.setAttribute("r", "5.5");
        tooltip.textContent = formatTooltip(pt);
        tooltip.style.left = `${(pt.x / w) * rect.width}px`;
        tooltip.style.top = `${(pt.y / h) * rect.height}px`;
        tooltip.style.display = "block";
      });
      el.addEventListener("mouseleave", () => {
        el.querySelector(".chart-guide")?.setAttribute("stroke-opacity", "0");
        el.querySelector(".chart-dot")?.setAttribute("r", "4");
        tooltip.style.display = "none";
      });
    });
  }

  function renderDonutChart(segments, centerTop, centerBottom) {
    const size = 168;
    const cx = size / 2;
    const cy = size / 2;
    const r = 61;
    const strokeW = 19;
    const circ = 2 * Math.PI * r;
    const total = segments.reduce((acc, s) => acc + s.value, 0);

    let arcs = "";
    if (total <= 0) {
      arcs = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="rgba(255, 220, 168,0.16)" stroke-width="${strokeW}"/>`;
    } else {
      let offset = 0;
      const nonZero = segments.filter((s) => s.value > 0);
      arcs = nonZero
        .map((s, idx) => {
          const frac = s.value / total;
          const len = frac * circ;
          const gap = nonZero.length > 1 ? 3.5 : 0;
          const dash = Math.max(0, len - gap);
          const seg = `<circle class="donut-seg" data-seg-label="${PeyUI.escapeHtml(s.label)}" cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${s.color}" stroke-width="${strokeW}" stroke-dasharray="${dash.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" stroke-linecap="butt" style="transition:stroke-width 180ms ease, opacity 180ms ease;animation-delay:${idx * 60}ms;"/>`;
          offset += len;
          return seg;
        })
        .join("");
    }

    return `<svg class="donut-svg" viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" role="img" aria-label="Distribución">
      <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="rgba(255, 220, 168,0.08)" stroke-width="${strokeW + 4}"/>
      <g transform="rotate(-90 ${cx} ${cy})">${arcs}</g>
      <text x="${cx}" y="${cy - 2}" text-anchor="middle" fill="#FAF7F2" font-size="22" font-weight="800" font-family="Inter, sans-serif">${centerTop}</text>
      <text x="${cx}" y="${cy + 16}" text-anchor="middle" fill="#B5A8CC" font-size="11.5" font-weight="600" font-family="Inter, sans-serif">${centerBottom}</text>
    </svg>`;
  }

  function renderSparklineSvg(values, color = "#FFBE3B") {
    if (!values || values.length < 2) {
      return "";
    }
    const w = 78;
    const h = 28;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = Math.max(1, max - min);
    const pts = values.map((v, i) => ({
      x: 3 + (i / (values.length - 1)) * (w - 6),
      y: h - 4 - ((v - min) / span) * (h - 9),
    }));
    const d = smoothPath(pts);
    const last = pts[pts.length - 1];
    return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true" style="overflow:visible;">
      <path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round"/>
      <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="3.2" fill="#0F0B1A" stroke="${color}" stroke-width="2"/>
    </svg>`;
  }

  function renderProgressRingSvg(pct, size = 66, stroke = 6, color = "#FFBE3B") {
    const clamped = Math.max(0, Math.min(100, Number(pct || 0)));
    const r = (size - stroke) / 2;
    const circ = 2 * Math.PI * r;
    const offset = circ - (clamped / 100) * circ;
    return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" aria-label="${clamped}%">
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="rgba(255, 220, 168,0.18)" stroke-width="${stroke}"/>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round" stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${offset.toFixed(2)}" transform="rotate(-90 ${size / 2} ${size / 2})"/>
      <text x="${size / 2}" y="${size / 2 + 4}" text-anchor="middle" fill="#FAF7F2" font-size="13" font-weight="800" font-family="Inter, sans-serif">${clamped}%</text>
    </svg>`;
  }

  function renderComparisonBarChart(tpvCost, codiCost) {
    const max = Math.max(tpvCost, 1);
    const tpvPct = Math.round((tpvCost / max) * 100);
    const codiPct = Math.max(2, Math.round((codiCost / max) * 100));
    return `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <div>
          <div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:6px;gap:8px;">
            <span style="font-weight:600;color:#D6CEE8;">Terminal bancaria (3.5% + IVA = 4.06%)</span>
            <span class="tabular-nums" style="font-weight:700;color:#FB7185;white-space:nowrap;">$${tpvCost.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} MXN</span>
          </div>
          <div style="height:10px;background:rgba(255, 220, 168,0.14);border-radius:999px;overflow:hidden;">
            <div style="width:${tpvPct}%;height:100%;background:linear-gradient(90deg,#8A4FFF,#FB7185);border-radius:999px;transition:width 200ms ease;"></div>
          </div>
        </div>
        <div>
          <div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:6px;gap:8px;">
            <span style="font-weight:600;color:#D6CEE8;">CoDi vía PeyPoints (0% comisión)</span>
            <span class="tabular-nums" style="font-weight:700;color:#FFBE3B;white-space:nowrap;">$${codiCost.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} MXN</span>
          </div>
          <div style="height:10px;background:rgba(255, 220, 168,0.14);border-radius:999px;overflow:hidden;">
            <div style="width:${codiPct}%;height:100%;background:linear-gradient(90deg,#E63E7A,#FFBE3B);border-radius:999px;"></div>
          </div>
        </div>
      </div>
    `;
  }

  global.PeyCharts = {
    renderAreaLineChart,
    renderDonutChart,
    renderSparklineSvg,
    renderProgressRingSvg,
    renderComparisonBarChart,
  };
})(window);
