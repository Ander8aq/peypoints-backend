/* ==========================================================================
   PeyPoints 3.0 — Módulo 5: Auditoría Técnica (Bitácora Persistente, WS & ROI)
   ========================================================================== */

(function (global) {
  function auditBadge(estado) {
    const s = String(estado || "OK").toUpperCase();
    if (s === "ERROR") return `<span class="badge badge-danger"><span class="badge-dot"></span>ERROR</span>`;
    if (s === "WARN") return `<span class="badge badge-amber"><span class="badge-dot"></span>ALERTA</span>`;
    return `<span class="badge badge-mint"><span class="badge-dot"></span>OK</span>`;
  }

  function tipoBadge(tipo) {
    const t = String(tipo || "").toUpperCase();
    if (t === "CONFIGURACION") return `<span class="badge badge-lavender">Configuración</span>`;
    if (t === "INTEGRACION") return `<span class="badge badge-turquoise">Integración</span>`;
    if (t === "ERROR") return `<span class="badge badge-danger">Error</span>`;
    if (t === "RECOMPENSA") return `<span class="badge badge-coral">Recompensa</span>`;
    return `<span class="badge badge-navy">Operación</span>`;
  }

  function renderAudit(container, state) {
    const orders = state.ordenes || [];
    const approved = orders.filter((o) => o.estado === "PAID" || o.estado === "REWARDED");
    const realVolume = approved.reduce((acc, o) => acc + Number(o.monto_mxn || 0), 0);
    const realSavings = approved.reduce((acc, o) => acc + PeyUI.calcTpvSavings(o.monto_mxn), 0);

    const ticket = Number(state.calcTicket || 85);
    const monthlyTx = Number(state.calcMonthlyTx || 450);
    const monthlyVolume = ticket * monthlyTx;
    const monthlyTpvCommission = PeyUI.calcTpvSavings(monthlyVolume);
    const annualSavings = monthlyTpvCommission * 12;

    const auditRows = state.auditLogs || [];

    const wsBadge =
      state.wsStatus === "connected"
        ? `<span class="badge badge-mint"><span class="badge-dot"></span>WebSocket activo</span>`
        : `<span class="badge badge-danger"><span class="badge-dot"></span>${PeyUI.escapeHtml(state.wsStatus)}</span>`;

    container.innerHTML = `
      <div class="view-header">
        <div>
          <h2 class="view-title">Auditoría técnica y ahorro</h2>
          <p class="view-desc">Registro persistente de operaciones, cambios de configuración, webhooks sanitizados y comparativa CoDi vs TPV.</p>
        </div>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
          ${wsBadge}
          <button type="button" class="btn btn-secondary btn-sm" id="btnRefreshAudit">${PeyIcons.icon("refresh", 14)} Actualizar bitácora</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btnWsPing">${PeyIcons.icon("zap", 14)} WS Ping</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btnWsReconnect">${PeyIcons.icon("refresh", 14)} Reconectar</button>
        </div>
      </div>

      <!-- Persistent Technical Audit Log -->
      <section class="card card--elevated" style="margin-bottom:18px;">
        <div class="card-header">
          <div>
            <h3 class="card-title">Registro técnico persistente (sanitizado)</h3>
            <p class="card-subtitle">Trazabilidad real en base de datos sin exposición de llaves, tokens ni secretos.</p>
          </div>
          <span class="badge badge-turquoise tabular-nums">${auditRows.length} evento(s)</span>
        </div>

        <div class="filters-bar" style="margin-bottom:14px;">
          <div class="segmented" role="tablist" aria-label="Filtrar categoría" style="flex-wrap:wrap;">
            ${[
              ["ALL", "Todos"],
              ["OPERACION", "Operaciones"],
              ["CONFIGURACION", "Configuración"],
              ["INTEGRACION", "Integración"],
              ["RECOMPENSA", "Recompensas"],
              ["ERROR", "Errores"],
            ]
              .map(
                ([val, label]) => `
              <button type="button" class="segmented-btn ${state.auditTypeFilter === val ? "is-active" : ""}" data-audit-tipo="${val}">${label}</button>`
              )
              .join("")}
          </div>

          <div style="display:flex;gap:8px;align-items:center;flex:1;min-width:210px;justify-content:flex-end;flex-wrap:wrap;">
            <div class="input-icon-wrap" style="flex:1;min-width:180px;max-width:260px;">
              <span class="input-icon">${PeyIcons.icon("search", 15)}</span>
              <input id="auditSearchInput" class="input" type="search" value="${PeyUI.escapeHtml(state.auditSearch)}" placeholder="Referencia, acción o detalle..." />
            </div>
            <select id="auditEstadoSelect" class="select" style="width:auto;min-width:130px;" aria-label="Filtrar estado auditoría">
              <option value="ALL" ${state.auditStatusFilter === "ALL" ? "selected" : ""}>Estado: Todos</option>
              <option value="OK" ${state.auditStatusFilter === "OK" ? "selected" : ""}>OK</option>
              <option value="WARN" ${state.auditStatusFilter === "WARN" ? "selected" : ""}>Alertas</option>
              <option value="ERROR" ${state.auditStatusFilter === "ERROR" ? "selected" : ""}>Errores</option>
            </select>
          </div>
        </div>

        ${
          state.auditLoading
            ? PeyUI.skeletonCards(2)
            : auditRows.length
              ? `<div style="display:flex;flex-direction:column;gap:10px;max-height:380px;overflow-y:auto;">
                  ${auditRows
                    .map(
                      (ev, idx) => `
                    <div class="audit-row-item">
                      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                          ${tipoBadge(ev.tipo)}
                          ${auditBadge(ev.estado)}
                          <strong class="mono" style="font-size:12px;color:var(--text-primary);">${PeyUI.escapeHtml(ev.accion)}</strong>
                          ${ev.referencia ? `<span class="mono" style="font-size:12px;color:var(--turquoise);">${PeyUI.escapeHtml(ev.referencia)}</span>` : ""}
                        </div>
                        <div style="display:flex;align-items:center;gap:8px;">
                          <span style="font-size:12px;color:var(--text-muted);">${PeyUI.formatDateTime(ev.creado_en)}</span>
                          ${
                            ev.metadata_json && Object.keys(ev.metadata_json).length
                              ? `<button type="button" class="btn btn-tertiary btn-sm" data-audit-inspect="${idx}" style="height:26px;padding:0 8px;">Detalle</button>`
                              : ""
                          }
                        </div>
                      </div>
                      <div style="font-size:13px;color:var(--text-secondary);margin-top:6px;">${PeyUI.escapeHtml(ev.detalle)}</div>
                      <pre class="ws-event-json" id="auditMeta-${idx}" style="display:none;margin-top:8px;">${PeyUI.escapeHtml(JSON.stringify(ev.metadata_json || {}, null, 2))}</pre>
                    </div>`
                    )
                    .join("")}
                </div>`
              : PeyUI.emptyState({
                  icon: "shield-check",
                  title: "Sin eventos registrados en este filtro",
                  desc: "Las operaciones CoDi, cambios de configuración, recompensas y alertas aparecerán aquí automáticamente.",
                })
        }
      </section>

      <!-- Savings Calculator + Real Server Stats -->
      <div class="grid grid-12" style="margin-bottom:18px;">
        <section class="card card--elevated span-6">
          <div class="card-header">
            <div>
              <h3 class="card-title">Calculadora de ahorro en comisiones</h3>
              <p class="card-subtitle">Fórmula del motor: TPV 4.06% (3.5% + IVA) vs CoDi 0%</p>
            </div>
            <span class="badge badge-neutral">Proyección interactiva</span>
          </div>

          <div class="grid grid-2" style="gap:14px;margin-bottom:16px;">
            <div class="field">
              <label class="field-label" for="calcTicketInput">
                <span>Ticket promedio (MXN)</span>
                <strong class="tabular-nums">${PeyUI.formatMXN(ticket, 0)}</strong>
              </label>
              <input id="calcTicketInput" type="range" min="15" max="1500" step="5" value="${ticket}" style="width:100%;accent-color:var(--turquoise);" />
            </div>
            <div class="field">
              <label class="field-label" for="calcTxInput">
                <span>Cobros mensuales</span>
                <strong class="tabular-nums">${monthlyTx} ops/mes</strong>
              </label>
              <input id="calcTxInput" type="range" min="20" max="5000" step="10" value="${monthlyTx}" style="width:100%;accent-color:var(--turquoise);" />
            </div>
          </div>

          <div id="calcComparisonChart" style="margin-bottom:16px;">
            ${PeyCharts.renderComparisonBarChart(monthlyTpvCommission, 0)}
          </div>

          <div class="grid grid-2" style="gap:12px;">
            <div style="background:var(--turquoise-soft);border:1px solid rgba(255, 190, 59,0.28);padding:14px;border-radius:12px;">
              <div style="font-size:12px;color:var(--turquoise);font-weight:600;">Ahorro mensual estimado</div>
              <div class="tabular-nums" id="calcMonthlyVal" style="font-size:1.5rem;font-weight:800;color:var(--text-primary);margin-top:3px;">${PeyUI.formatMXN(monthlyTpvCommission)}</div>
            </div>
            <div style="background:var(--blue-soft);border:1px solid rgba(255, 91, 145,0.3);padding:14px;border-radius:12px;">
              <div style="font-size:12px;color:var(--cyan-300);font-weight:600;">Ahorro anual estimado</div>
              <div class="tabular-nums" id="calcAnnualVal" style="font-size:1.5rem;font-weight:800;color:var(--text-primary);margin-top:3px;">${PeyUI.formatMXN(annualSavings)}</div>
            </div>
          </div>
        </section>

        <section class="card card--obsidian span-6">
          <div class="card-header">
            <div>
              <h3 class="card-title">Datos reales acumulados del servidor</h3>
              <p class="card-subtitle">Calculado directamente desde las órdenes registradas en base de datos</p>
            </div>
            <span class="badge badge-mint">Datos en vivo</span>
          </div>

          <div class="grid grid-2" style="gap:12px;margin-bottom:16px;">
            <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:14px;border-radius:12px;">
              <div style="font-size:12px;color:var(--text-muted);font-weight:600;">Volumen real aprobado</div>
              <div class="tabular-nums" style="font-size:1.45rem;font-weight:700;color:var(--text-primary);margin-top:3px;">${PeyUI.formatMXN(realVolume)}</div>
            </div>
            <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:14px;border-radius:12px;">
              <div style="font-size:12px;color:var(--text-muted);font-weight:600;">Ahorro real generado</div>
              <div class="tabular-nums" style="font-size:1.45rem;font-weight:700;color:var(--turquoise);margin-top:3px;">${PeyUI.formatMXN(realSavings)}</div>
            </div>
          </div>

          <div style="border-top:1px solid var(--border-subtle);padding-top:14px;">
            <div style="font-size:13px;font-weight:600;color:var(--text-primary);margin-bottom:10px;">Estado de transacciones recientes</div>
            <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;text-align:center;">
              <div style="padding:10px;border:1px solid var(--border-subtle);background:rgba(15, 11, 26,0.85);border-radius:10px;">
                <div style="font-size:18px;font-weight:700;color:var(--mint);">${approved.length}</div>
                <div style="font-size:11px;color:var(--text-muted);">Aprobadas</div>
              </div>
              <div style="padding:10px;border:1px solid var(--border-subtle);background:rgba(15, 11, 26,0.85);border-radius:10px;">
                <div style="font-size:18px;font-weight:700;color:var(--amber);">${orders.filter((o) => o.estado === "PENDING").length}</div>
                <div style="font-size:11px;color:var(--text-muted);">Pendientes</div>
              </div>
              <div style="padding:10px;border:1px solid var(--border-subtle);background:rgba(15, 11, 26,0.85);border-radius:10px;">
                <div style="font-size:18px;font-weight:700;color:var(--text-secondary);">${orders.filter((o) => o.estado === "EXPIRED").length}</div>
                <div style="font-size:11px;color:var(--text-muted);">Expiradas</div>
              </div>
              <div style="padding:10px;border:1px solid var(--border-subtle);background:rgba(15, 11, 26,0.85);border-radius:10px;">
                <div style="font-size:18px;font-weight:700;color:var(--danger);">${orders.filter((o) => o.estado === "REJECTED" || o.estado === "FAILED").length}</div>
                <div style="font-size:11px;color:var(--text-muted);">Rechaz. / Fall.</div>
              </div>
            </div>
            <div style="margin-top:14px;display:flex;justify-content:space-between;align-items:center;font-size:12px;color:var(--text-muted);">
              <span>Modo Pey activo: <strong class="mono" style="color:var(--text-secondary);">${PeyUI.escapeHtml(state.health?.pey_mode || "—")}</strong></span>
              <span>Motor DB: <strong class="mono" style="color:var(--text-secondary);">${PeyUI.escapeHtml(state.health?.db_backend || "—")}</strong></span>
            </div>
          </div>
        </section>
      </div>

      <!-- Real-Time WebSocket Stream -->
      <section class="card card--obsidian">
        <div class="card-header">
          <div>
            <h3 class="card-title">Stream WebSocket en vivo (/ws/tablero)</h3>
            <p class="card-subtitle">Tramas Standard Webhooks y notificaciones transmitidas en esta sesión</p>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" id="btnClearWsLogs">Limpiar consola</button>
        </div>

        ${
          state.wsLogs.length
            ? `<div class="ws-feed">
                ${state.wsLogs
                  .map(
                    (ev, idx) => `
                  <div class="ws-event-item">
                    <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                      <div style="display:flex;align-items:center;gap:8px;">
                        <span class="badge ${ev.isPaid ? "badge-mint" : "badge-turquoise"}">${PeyUI.escapeHtml(ev.tag)}</span>
                        <span class="mono" style="font-size:12px;color:var(--text-muted);">${PeyUI.escapeHtml(ev.time)}</span>
                      </div>
                      <div style="display:flex;align-items:center;gap:8px;">
                        ${ev.data?.num_ref ? `<span class="mono" style="font-size:12px;font-weight:600;">${PeyUI.escapeHtml(ev.data.num_ref)}</span>` : ""}
                        <button type="button" class="btn btn-tertiary btn-sm" data-copy-ws="${idx}">
                          ${PeyIcons.icon("copy", 13)} Copiar
                        </button>
                      </div>
                    </div>
                    <pre class="ws-event-json">${PeyUI.escapeHtml(typeof ev.data === "string" ? ev.data : JSON.stringify(ev.data, null, 2))}</pre>
                  </div>`
                  )
                  .join("")}
              </div>`
            : PeyUI.emptyState({
                icon: "terminal",
                title: "Esperando eventos del servidor",
                desc: "Pulsa 'WS Ping' o confirma un pago CoDi para inspeccionar el payload en vivo.",
              })
        }
      </section>
    `;

    container.querySelectorAll("[data-audit-tipo]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.auditTypeFilter = btn.dataset.auditTipo;
        global.PeyApp.refreshAudit();
      });
    });

    container.querySelector("#auditEstadoSelect")?.addEventListener("change", (e) => {
      state.auditStatusFilter = e.target.value;
      global.PeyApp.refreshAudit();
    });

    let searchTimer = null;
    container.querySelector("#auditSearchInput")?.addEventListener("input", (e) => {
      state.auditSearch = e.target.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => global.PeyApp.refreshAudit(), 240);
    });

    container.querySelector("#btnRefreshAudit")?.addEventListener("click", () => global.PeyApp.refreshAudit());

    container.querySelectorAll("[data-audit-inspect]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pre = container.querySelector(`#auditMeta-${btn.dataset.auditInspect}`);
        if (pre) {
          const open = pre.style.display === "block";
          pre.style.display = open ? "none" : "block";
          btn.textContent = open ? "Detalle" : "Ocultar";
        }
      });
    });

    const updateCalc = () => {
      const t = Number(state.calcTicket);
      const m = Number(state.calcMonthlyTx);
      const monthly = PeyUI.calcTpvSavings(t * m);
      const annual = monthly * 12;
      const chart = container.querySelector("#calcComparisonChart");
      if (chart) chart.innerHTML = PeyCharts.renderComparisonBarChart(monthly, 0);
      const mEl = container.querySelector("#calcMonthlyVal");
      const aEl = container.querySelector("#calcAnnualVal");
      if (mEl) mEl.textContent = PeyUI.formatMXN(monthly);
      if (aEl) aEl.textContent = PeyUI.formatMXN(annual);
    };

    container.querySelector("#calcTicketInput")?.addEventListener("input", (e) => {
      state.calcTicket = Number(e.target.value);
      const lbl = container.querySelector("label[for='calcTicketInput'] strong");
      if (lbl) lbl.textContent = PeyUI.formatMXN(state.calcTicket, 0);
      updateCalc();
    });

    container.querySelector("#calcTxInput")?.addEventListener("input", (e) => {
      state.calcMonthlyTx = Number(e.target.value);
      const lbl = container.querySelector("label[for='calcTxInput'] strong");
      if (lbl) lbl.textContent = `${state.calcMonthlyTx} ops/mes`;
      updateCalc();
    });

    container.querySelector("#btnWsPing")?.addEventListener("click", () => global.PeyApp.sendWsPing());
    container.querySelector("#btnWsReconnect")?.addEventListener("click", () => global.PeyApp.connectWs());
    container.querySelector("#btnClearWsLogs")?.addEventListener("click", () => {
      state.wsLogs = [];
      PeyState.notify("ws-clear");
    });

    container.querySelectorAll("[data-copy-ws]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ev = state.wsLogs[Number(btn.dataset.copyWs)];
        if (!ev) return;
        const text = typeof ev.data === "string" ? ev.data : JSON.stringify(ev.data, null, 2);
        PeyUI.copyText(text, "Payload copiado");
      });
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.audit = renderAudit;
})(window);
