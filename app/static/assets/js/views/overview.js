/* ==========================================================================
   PeyPoints 3.0 — Módulo Resumen: Futuristic Fintech & Holographic Loyalty
   ========================================================================== */

(function (global) {
  function splitPeriodOrders(orders, days) {
    const now = Date.now();
    const ms = days * 24 * 60 * 60 * 1000;
    const currentStart = now - ms;
    const prevStart = currentStart - ms;

    const current = [];
    const previous = [];
    for (const o of orders) {
      const dt = new Date(o.date_paid || o.creado_en).getTime();
      if (Number.isNaN(dt) || dt >= currentStart) {
        current.push(o);
      } else if (days < 365 && dt >= prevStart && dt < currentStart) {
        previous.push(o);
      }
    }
    return { current, previous };
  }

  function computePercentDelta(currVal, prevVal) {
    if (!prevVal || prevVal <= 0) return null;
    return ((currVal - prevVal) / prevVal) * 100;
  }

  function buildTimeSeries(orders, metric) {
    const approved = orders
      .filter((o) => o.estado === "PAID" || o.estado === "REWARDED")
      .slice()
      .sort((a, b) => new Date(a.date_paid || a.creado_en) - new Date(b.date_paid || b.creado_en));

    if (!approved.length) return [];

    const dayKeys = new Set(
      approved.map((o) => new Date(o.date_paid || o.creado_en).toLocaleDateString("es-MX"))
    );
    const groupByTime = dayKeys.size <= 1;

    const buckets = new Map();
    for (const o of approved) {
      const d = new Date(o.date_paid || o.creado_en);
      const label = groupByTime
        ? d.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })
        : d.toLocaleDateString("es-MX", { day: "numeric", month: "short" });
      const prev = buckets.get(label) || 0;
      const inc =
        metric === "cobros"
          ? 1
          : metric === "ahorro"
            ? PeyUI.calcTpvSavings(o.monto_mxn)
            : Number(o.monto_mxn || 0);
      buckets.set(label, Number((prev + inc).toFixed(2)));
    }

    return Array.from(buckets.entries()).map(([label, value]) => ({ label, value }));
  }

  function formatRuleDetail(cfg) {
    if (!cfg) return { benefit: "Por configurar", condition: "Define reglas en Programa de lealtad" };
    const r = cfg.regla_json || {};
    if (cfg.modo_lealtad === "VISITS") {
      return {
        benefit: r.premio_descripcion || "Bebida Gratis de 12 oz",
        condition: `${r.visitas_meta || 5} visitas con ticket mínimo de ${PeyUI.formatMXN(r.monto_minimo_ticket ?? r.monto_minimo ?? 0.01)}`,
      };
    }
    if (cfg.modo_lealtad === "POINTS") {
      const pct = Math.round(Number(r.porcentaje_cashback || 0.05) * 100);
      return {
        benefit: `${pct}% cashback en puntos`,
        condition: "Acreditado automáticamente en cada pago CoDi",
      };
    }
    if (cfg.modo_lealtad === "SPEND_GOAL") {
      return {
        benefit: r.premio_descripcion || "Bono de descuento",
        condition: `Meta acumulada de ${PeyUI.formatMXN(r.meta_mxn || 500)} MXN`,
      };
    }
    return {
      benefit: "Descuentos VIP (10% Plata / 15% Oro)",
      condition: `Ascenso con ${r.umbral_plata || 5} pagos Plata y ${r.umbral_oro || 10} Oro`,
    };
  }

  function renderHoloPassPreviewBody(cfg) {
    const r = cfg?.regla_json || {};
    const modo = cfg?.modo_lealtad || "VISITS";
    if (modo === "VISITS") {
      const total = Math.min(8, Math.max(1, Number(r.visitas_meta || 5)));
      const filled = Math.max(1, total - 1);
      return `
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;color:rgba(250, 247, 242,0.8);">
          <span>Colección de sellos</span>
          <strong class="tabular-nums">${filled} / ${total}</strong>
        </div>
        <div style="display:grid;grid-template-columns:repeat(${Math.min(5, total)},1fr);gap:8px;margin-top:8px;">
          ${Array.from({ length: Math.min(5, total) })
            .map(
              (_, i) => `
            <div style="height:36px;border-radius:11px;display:flex;align-items:center;justify-content:center;font-size:11.5px;font-weight:700;${
              i < filled
                ? "background:rgba(255, 190, 59,0.28);border:1px solid rgba(255,190,59,0.85);color:#FFBE3B;box-shadow:0 0 12px rgba(255, 190, 59,0.3);"
                : "background:rgba(15, 11, 26,0.45);border:1px dashed rgba(250, 247, 242,0.3);color:rgba(250, 247, 242,0.6);"
            }">${i < filled ? PeyIcons.icon("coffee", 14) : i + 1}</div>`
            )
            .join("")}
        </div>
      `;
    }
    if (modo === "POINTS") {
      const pct = Math.round(Number(r.porcentaje_cashback || 0.05) * 100);
      return `
        <div style="font-size:12px;color:rgba(250, 247, 242,0.78);">Tasa de cashback vigente</div>
        <div class="tabular-nums" style="font-size:1.85rem;font-weight:800;line-height:1.1;margin-top:4px;color:#FAF7F2;">
          ${pct}% <span style="font-size:13px;font-weight:600;color:#48E0B2;">en puntos CoDi</span>
        </div>
      `;
    }
    if (modo === "SPEND_GOAL") {
      const meta = Number(r.meta_mxn || 500);
      return `
        <div style="display:flex;justify-content:space-between;font-size:12px;color:rgba(250, 247, 242,0.82);margin-bottom:8px;">
          <span>Meta de consumo</span>
          <strong class="tabular-nums">${PeyUI.formatMXN(meta)}</strong>
        </div>
        <div class="progress-track" style="background:rgba(15, 11, 26,0.5);">
          <div class="progress-fill progress-fill--coral" style="width:68%;"></div>
        </div>
      `;
    }
    return `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
        <div>
          <div style="font-size:11.5px;color:rgba(250, 247, 242,0.75);">Membresía escalable</div>
          <div style="font-size:1.35rem;font-weight:800;color:#FAF7F2;">BRONCE · PLATA · ORO</div>
        </div>
        <span class="badge badge-coral">VIP</span>
      </div>
    `;
  }

  function renderOverview(container, state) {
    const { current: filtered, previous: prevOrders } = splitPeriodOrders(
      state.ordenes,
      state.periodDays
    );
    const approved = filtered.filter((o) => o.estado === "PAID" || o.estado === "REWARDED");
    const prevApproved = prevOrders.filter((o) => o.estado === "PAID" || o.estado === "REWARDED");
    const pending = filtered.filter((o) => o.estado === "PENDING");
    const expired = filtered.filter((o) => o.estado === "EXPIRED");
    const rejected = filtered.filter((o) => o.estado === "REJECTED");
    const rewarded = filtered.filter((o) => o.estado === "REWARDED");

    const totalSales = approved.reduce((acc, o) => acc + Number(o.monto_mxn || 0), 0);
    const prevSales = prevApproved.reduce((acc, o) => acc + Number(o.monto_mxn || 0), 0);
    const salesDelta = computePercentDelta(totalSales, prevSales);
    const opsDelta = computePercentDelta(filtered.length, prevOrders.length);
    const approvedDelta = computePercentDelta(approved.length, prevApproved.length);

    const totalCount = approved.length;
    const avgTicket = totalCount > 0 ? totalSales / totalCount : 0;
    const totalSavings = approved.reduce((acc, o) => acc + PeyUI.calcTpvSavings(o.monto_mxn), 0);
    const approvalRate = filtered.length ? Math.round((totalCount / filtered.length) * 100) : 0;

    const uniqueCustomers = new Set(filtered.map((o) => o.cliente_telefono).filter(Boolean)).size;
    const prevCustomers = new Set(prevOrders.map((o) => o.cliente_telefono).filter(Boolean)).size;
    const customerDelta = computePercentDelta(uniqueCustomers, prevCustomers);

    const rewardedCount = rewarded.length;
    const paidOnlyCount = filtered.filter((o) => o.estado === "PAID").length;
    const totalFiltered = filtered.length || 1;
    const rewardedShare = approved.length ? Math.round((rewardedCount / approved.length) * 100) : 0;

    const donutSegments = [
      { label: "Lealtad aplicada", value: rewardedCount, color: "#FF5B91" },
      { label: "Pago CoDi estándar", value: paidOnlyCount, color: "#48E0B2" },
      { label: "Pendientes", value: pending.length, color: "#FBBF24" },
      { label: "Expiradas", value: expired.length, color: "#B5A8CC" },
      ...(rejected.length ? [{ label: "Rechazadas", value: rejected.length, color: "#FB7185" }] : []),
    ];

    const sparkValues = approved
      .slice()
      .sort((a, b) => new Date(a.date_paid || a.creado_en) - new Date(b.date_paid || b.creado_en))
      .slice(-8)
      .map((o) => Number(o.monto_mxn || 0));

    const knownClients = PeyState.getKnownClients().slice(0, 3);
    const cfg = state.config;
    const activeMode = cfg ? PeyUI.modeLabel(cfg.modo_lealtad) : "Sellos por visita";
    const ruleInfo = formatRuleDetail(cfg);
    const recentMovements = state.ordenes.slice(0, 6);

    container.innerHTML = `
      <!-- BLOQUE FINANCIERO PRINCIPAL -->
      <section aria-label="Total cobrado vía CoDi" class="hero-finance-stage">
        <div class="hero-geo-waves">${PeyUI.geoWavesSvg("hero-stage")}</div>

        <div class="hero-finance-primary">
          <div class="hero-eyebrow-row">
            <span class="hero-eyebrow">
              <span class="status-dot is-ok"></span>
              Total cobrado vía CoDi
            </span>
            <select id="overviewPeriodSelect" class="hero-period-select" aria-label="Periodo">
              <option value="7" ${state.periodDays === 7 ? "selected" : ""}>Últimos 7 días</option>
              <option value="30" ${state.periodDays === 30 ? "selected" : ""}>Últimos 30 días</option>
              <option value="365" ${state.periodDays === 365 ? "selected" : ""}>Todo el historial</option>
            </select>
          </div>

          <div>
            <div class="hero-amount-wrap">
              <span class="hero-amount tabular-nums" data-count-to="${totalSales.toFixed(2)}" data-count-prefix="$" data-count-decimals="2">${PeyUI.formatMXN(totalSales)}</span>
              <span class="hero-currency">MXN</span>
              ${
                salesDelta !== null
                  ? `<span class="hero-delta-pill">${salesDelta >= 0 ? "↑" : "↓"} ${Math.abs(salesDelta).toFixed(1)}% vs periodo previo</span>`
                  : `<span class="hero-delta-pill">0% comisión CoDi</span>`
              }
            </div>
            <div class="hero-context-line">
              <span>Ticket promedio <strong style="color:#FAF7F2;" class="tabular-nums">${PeyUI.formatMXN(avgTicket)}</strong></span>
              <span class="hero-context-sep" aria-hidden="true">•</span>
              <span><strong style="color:#FAF7F2;" class="tabular-nums">${totalCount}</strong> cobro(s) confirmado(s)</span>
            </div>
          </div>

          <div class="hero-actions">
            <button type="button" class="btn btn-primary" data-nav="charge">
              ${PeyIcons.icon("qr-code", 16)} Nuevo cobro CoDi
            </button>
            <button type="button" class="btn btn-secondary" data-nav="live">
              ${PeyIcons.icon("activity", 15)} Pagos en vivo
            </button>
          </div>
        </div>

        <div class="hero-finance-secondary">
          <div class="savings-stack">
            <div class="savings-stack-back" aria-hidden="true">
              <span>TPV Tradicional 4.06%</span>
              <span>Evitada</span>
            </div>
            <div class="hero-savings-box">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                <span class="hero-eyebrow" style="color:var(--mint);">Ahorro en comisiones</span>
                <span style="color:var(--turquoise);" data-tooltip="Ahorro frente a TPV tradicional (3.5% + IVA = 4.06%)">${PeyIcons.icon("coins", 16)}</span>
              </div>
              <div class="hero-savings-val tabular-nums" data-count-to="${totalSavings.toFixed(2)}" data-count-prefix="$" data-count-decimals="2">${PeyUI.formatMXN(totalSavings)}</div>
              <div class="hero-savings-sub">Comisión bancaria evitada frente a TPV (4.06%)</div>
            </div>
          </div>

          <div class="hero-inline-metrics">
            <div>
              <div class="hero-inline-label">Costo CoDi efectivo</div>
              <div class="hero-inline-val tabular-nums" style="color:var(--turquoise);">$0.00 MXN</div>
            </div>
            <div>
              <div class="hero-inline-label">Tasa de aprobación</div>
              <div class="hero-inline-val tabular-nums">${approvalRate}% (${totalCount}/${filtered.length})</div>
            </div>
          </div>
        </div>
      </section>

      <!-- INDICADORES KPI DIFERENCIADOS -->
      <section aria-label="Indicadores financieros" class="dark-indicators-grid">
        <article class="indicator-card indicator-card--cyan">
          <div class="indicator-top">
            <span class="indicator-label">Operaciones realizadas</span>
            <span class="indicator-icon" style="color:var(--cyan-300);background:var(--cyan-soft);">${PeyIcons.icon("activity", 16)}</span>
          </div>
          <div class="indicator-mid">
            <div class="indicator-value tabular-nums" data-count-to="${filtered.length}" data-count-decimals="0">${filtered.length}</div>
            <div class="indicator-spark">${PeyCharts.renderSparklineSvg(sparkValues, "#A77BFF")}</div>
          </div>
          <div class="indicator-foot">
            <span>${opsDelta !== null ? `${opsDelta >= 0 ? "↑" : "↓"} ${Math.abs(opsDelta).toFixed(0)}% vs previo` : `${pending.length} pend. · ${expired.length + rejected.length} exp/rec`}</span>
            <span class="badge badge-navy" style="padding:2px 8px;">En vivo</span>
          </div>
        </article>

        <article class="indicator-card indicator-card--turquoise">
          <div class="indicator-top">
            <span class="indicator-label">Clientes activos</span>
            <span class="indicator-icon" style="color:var(--turquoise);background:var(--turquoise-soft);">${PeyIcons.icon("users", 16)}</span>
          </div>
          <div class="indicator-mid">
            <div class="indicator-value tabular-nums" data-count-to="${uniqueCustomers}" data-count-decimals="0">${uniqueCustomers}</div>
            <div class="avatar-stack" aria-hidden="true">
              ${knownClients
                .map((kc) => `<span class="avatar-pill">${PeyUI.escapeHtml((kc.nombre || "C").charAt(0).toUpperCase())}</span>`)
                .join("")}
            </div>
          </div>
          <div class="indicator-foot">
            <span>${customerDelta !== null ? `${customerDelta >= 0 ? "↑" : "↓"} ${Math.abs(customerDelta).toFixed(0)}% vs previo` : "Teléfonos únicos"}</span>
            <button type="button" class="btn btn-tertiary btn-sm" data-nav="customers" style="height:24px;padding:0 6px;">CRM →</button>
          </div>
        </article>

        <article class="indicator-card indicator-card--mint">
          <div class="indicator-top">
            <span class="indicator-label">Cobros aprobados</span>
            <span class="indicator-icon" style="color:var(--mint);background:var(--mint-soft);">${PeyIcons.icon("check-circle", 16)}</span>
          </div>
          <div class="indicator-mid">
            <div class="indicator-value tabular-nums" data-count-to="${totalCount}" data-count-decimals="0">${totalCount}</div>
            <div class="indicator-spark">${PeyCharts.renderProgressRingSvg(approvalRate, 44, 4.5, "#48E0B2")}</div>
          </div>
          <div class="indicator-foot">
            <span style="color:var(--mint);font-weight:600;">${approvalRate}% efectividad${approvedDelta !== null ? ` · ${approvedDelta >= 0 ? "↑" : "↓"}${Math.abs(approvedDelta).toFixed(0)}%` : ""}</span>
          </div>
        </article>

        <article class="indicator-card indicator-card--holo">
          <div class="indicator-top">
            <span class="indicator-label">Programa de lealtad</span>
            <span class="indicator-icon" style="color:var(--coral);background:var(--coral-soft);">${PeyIcons.icon("heart", 16)}</span>
          </div>
          <div style="font-size:1.08rem;font-weight:700;color:var(--text-primary);line-height:1.25;">${PeyUI.escapeHtml(activeMode)}</div>
          <div class="indicator-foot">
            <span class="badge ${cfg?.activo !== false ? "badge-mint" : "badge-amber"}">
              <span class="badge-dot"></span>${cfg?.activo !== false ? "Activo" : "Pausado"}
            </span>
            <button type="button" class="btn btn-tertiary btn-sm" data-nav="loyalty" style="height:24px;padding:0 6px;">Editar →</button>
          </div>
        </article>
      </section>

      <!-- ANALÍTICA (2 Columnas) -->
      <section aria-label="Analítica" class="grid grid-12" style="margin-bottom:20px;">
        <div class="card card--elevated span-7">
          <div class="card-header">
            <div>
              <h3 class="card-title">Evolución de ventas</h3>
              <p class="card-subtitle">Datos reales de cobros CoDi confirmados</p>
            </div>
            <select id="overviewMetricSelect" class="select" style="width:auto;min-width:155px;height:36px;" aria-label="Métrica">
              <option value="ventas" ${state.overviewMetric === "ventas" ? "selected" : ""}>Ventas (MXN)</option>
              <option value="cobros" ${state.overviewMetric === "cobros" ? "selected" : ""}>Cantidad de cobros</option>
              <option value="ahorro" ${state.overviewMetric === "ahorro" ? "selected" : ""}>Ahorro en comisiones</option>
            </select>
          </div>
          <div id="overviewAreaChart"></div>
        </div>

        <div class="card card--elevated span-5">
          <div class="card-header">
            <div>
              <h3 class="card-title">Estado de pagos y recompensas</h3>
              <p class="card-subtitle">Distribución proporcional de cobros</p>
            </div>
            <span class="badge badge-turquoise tabular-nums">${filtered.length} ops</span>
          </div>
          <div class="donut-layout" style="flex:1;align-content:center;">
            <div id="overviewDonutWrap">${PeyCharts.renderDonutChart(donutSegments, String(filtered.length), "cobros")}</div>
            <div class="donut-legend">
              ${donutSegments
                .map((s) => {
                  const pct = filtered.length ? Math.round((s.value / totalFiltered) * 100) : 0;
                  return `
                  <div class="donut-legend-row" data-donut-legend="${PeyUI.escapeHtml(s.label)}">
                    <div class="donut-legend-left">
                      <span class="donut-swatch" style="background:${s.color};box-shadow:0 0 8px ${s.color};"></span>
                      <span>${s.label}</span>
                    </div>
                    <strong class="tabular-nums" style="color:var(--text-primary);">${s.value} <span style="color:var(--text-muted);font-weight:500;">(${pct}%)</span></strong>
                  </div>`;
                })
                .join("")}
            </div>
          </div>
        </div>
      </section>

      <!-- MOVIMIENTOS RECIENTES (Ledger Financiero Premium) -->
      <section aria-label="Movimientos recientes" style="margin-bottom:20px;">
        <div class="editorial-section-head">
          <div>
            <h3 class="editorial-section-title">Movimientos recientes</h3>
            <p class="editorial-section-sub">Transacciones CoDi más recientes con desglose completo.</p>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="live">
            Ver todos los cobros ${PeyIcons.icon("arrow-right", 14)}
          </button>
        </div>

        ${
          recentMovements.length
            ? `
          <div class="ledger-sheet desktop-movements-table">
            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Cliente</th>
                    <th>Referencia</th>
                    <th>Fecha</th>
                    <th>Método</th>
                    <th>Estado</th>
                    <th class="num">Importe</th>
                  </tr>
                </thead>
                <tbody>
                  ${recentMovements
                    .map(
                      (o) => `
                    <tr>
                      <td><strong style="color:var(--text-primary);">${PeyUI.escapeHtml(o.cliente_nombre)}</strong></td>
                      <td class="mono" style="font-size:12px;color:var(--text-muted);">${PeyUI.escapeHtml(o.num_ref)}</td>
                      <td style="font-size:13px;color:var(--text-secondary);white-space:nowrap;">${PeyUI.formatDateTime(o.date_paid || o.creado_en)}</td>
                      <td>
                        <div style="display:inline-flex;align-items:center;gap:8px;">
                          <span class="ledger-method-icon">${PeyIcons.icon(o.canal === "QR" ? "qr-code" : "smartphone", 14)}</span>
                          <span style="font-weight:600;color:var(--text-primary);">CoDi ${o.canal}</span>
                        </div>
                      </td>
                      <td>${PeyUI.statusBadge(o.estado)}</td>
                      <td class="num tabular-nums"><strong style="color:var(--text-primary);font-size:14px;">${PeyUI.formatMXN(o.monto_mxn)}</strong></td>
                    </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>
          </div>

          <div class="mobile-movements-list">
            ${recentMovements
              .map(
                (o) => `
              <div class="mobile-order-card">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">
                  <div>
                    <div style="font-weight:700;color:var(--text-primary);">${PeyUI.escapeHtml(o.cliente_nombre)}</div>
                    <div class="mono" style="font-size:11.5px;color:var(--text-muted);">${PeyUI.escapeHtml(o.num_ref)}</div>
                  </div>
                  <div class="tabular-nums" style="font-weight:700;font-size:15px;color:var(--text-primary);">${PeyUI.formatMXN(o.monto_mxn)}</div>
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                  <div style="display:flex;gap:6px;align-items:center;">
                    ${PeyUI.statusBadge(o.estado)}
                    <span class="badge badge-neutral">CoDi ${o.canal}</span>
                  </div>
                  <span style="font-size:12px;color:var(--text-muted);">${PeyUI.formatDateTime(o.date_paid || o.creado_en)}</span>
                </div>
              </div>`
              )
              .join("")}
          </div>
          `
            : `<div class="card">${PeyUI.emptyState({
                icon: "qr-code",
                title: "Aún no hay movimientos registrados",
                desc: "Emite tu primer cobro CoDi desde el módulo Cobrar para visualizarlo aquí.",
                actionHtml: `<button type="button" class="btn btn-primary btn-sm" data-nav="charge">Crear primer cobro</button>`,
              })}</div>`
        }
      </section>

      <!-- PROGRAMA DE LEALTAD HOLOGRÁFICO (Ginko + Village Key Collectible Pass) -->
      <section aria-label="Programa de lealtad" class="loyalty-holo-stage">
        <div>
          <div class="loyalty-glass-eyebrow">
            ${PeyIcons.icon("sparkles", 13)}
            <span>Membresía Digital Holográfica</span>
          </div>
          <h3 class="loyalty-glass-title">${PeyUI.escapeHtml(activeMode)}</h3>
          <p class="loyalty-glass-desc">${PeyUI.escapeHtml(ruleInfo.condition)} · ${cfg?.activo !== false ? "Beneficio activo automáticamente al confirmar cada pago CoDi." : "Programa pausado temporalmente."}</p>

          <div class="loyalty-meta-pills">
            <span class="badge badge-coral">${PeyIcons.icon("gift", 12)} ${PeyUI.escapeHtml(ruleInfo.benefit)}</span>
            <span class="badge badge-turquoise tabular-nums">${rewardedCount}/${approved.length} pagos premiados (${rewardedShare}%)</span>
          </div>

          <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:18px;">
            <button type="button" class="btn btn-turquoise" data-nav="loyalty">
              ${PeyIcons.icon("settings", 15)} Configurar programa
            </button>
            <button type="button" class="btn btn-secondary" data-nav="wallet">
              ${PeyIcons.icon("wallet", 15)} Vista tarjeta cliente
            </button>
          </div>
        </div>

        <div class="holo-pass">
          <div class="holo-pass-waves">${PeyUI.geoWavesSvg("overview-holo")}</div>
          <div class="holo-pass-content">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
              <div style="display:flex;align-items:center;gap:10px;">
                <img class="brand-logo" src="assets/img/logo.png" alt="" style="width:30px;height:30px;" />
                <div>
                  <div style="font-weight:700;font-size:14px;color:#FAF7F2;">${PeyUI.escapeHtml(cfg?.nombre_negocio || "Comercio")}</div>
                  <div style="font-size:11px;color:rgba(250, 247, 242,0.74);">PeyPoints Pass · ${PeyUI.escapeHtml(activeMode)}</div>
                </div>
              </div>
              <span class="holo-chip-mark">
                <span class="badge-dot" style="color:${cfg?.activo !== false ? "#48E0B2" : "#FBBF24"};"></span>
                ${cfg?.activo !== false ? "ACTIVO" : "PAUSADO"}
              </span>
            </div>

            ${renderHoloPassPreviewBody(cfg)}

            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding-top:10px;border-top:1px solid rgba(255,255,255,0.16);">
              <div>
                <div style="font-size:10.5px;text-transform:uppercase;letter-spacing:0.08em;color:rgba(250, 247, 242,0.68);">Beneficio vigente</div>
                <div style="font-weight:700;font-size:13.5px;color:#FAF7F2;">${PeyUI.escapeHtml(ruleInfo.benefit)}</div>
              </div>
              <div class="holo-orb-slot" aria-hidden="true">${PeyUI.holoOrbSvg("orb", "ov-pass")}</div>
            </div>
          </div>
        </div>
      </section>
    `;

    const chartEl = container.querySelector("#overviewAreaChart");
    const metric = state.overviewMetric;
    const series = buildTimeSeries(filtered, metric);
    PeyCharts.renderAreaLineChart(chartEl, series, {
      color: metric === "ahorro" ? "#48E0B2" : metric === "cobros" ? "#FF5B91" : "#FFBE3B",
      formatY: (v) =>
        metric === "cobros" ? `${Math.round(v)}` : PeyUI.formatMXN(v, 0),
      formatTooltip: (d) =>
        metric === "cobros"
          ? `${d.label}: ${d.value} cobro(s)`
          : `${d.label}: ${PeyUI.formatMXN(d.value)} MXN`,
    });

    // Interactive Donut legend highlight
    const donutSegs = container.querySelectorAll("#overviewDonutWrap .donut-seg");
    container.querySelectorAll("[data-donut-legend]").forEach((row) => {
      const target = row.dataset.donutLegend;
      row.addEventListener("mouseenter", () => {
        row.classList.add("is-highlighted");
        donutSegs.forEach((seg) => {
          seg.style.opacity = seg.dataset.segLabel === target ? "1" : "0.35";
          if (seg.dataset.segLabel === target) seg.setAttribute("stroke-width", "22");
        });
      });
      row.addEventListener("mouseleave", () => {
        row.classList.remove("is-highlighted");
        donutSegs.forEach((seg) => {
          seg.style.opacity = "1";
          seg.setAttribute("stroke-width", "19");
        });
      });
    });

    container.querySelector("#overviewPeriodSelect")?.addEventListener("change", (e) => {
      state.periodDays = Number(e.target.value);
      PeyState.notify("period");
    });

    container.querySelector("#overviewMetricSelect")?.addEventListener("change", (e) => {
      state.overviewMetric = e.target.value;
      PeyState.notify("metric");
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.overview = renderOverview;
})(window);
