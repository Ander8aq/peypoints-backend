/* ==========================================================================
   PeyPoints 3.0 — Módulo 2: Pagos en Vivo (Real-Time Operations & Inspector)
   ========================================================================== */

(function (global) {
  const PAGE_SIZE = 10;

  function matchesStatus(o, filter) {
    if (filter === "ALL") return true;
    if (filter === "APPROVED") return o.estado === "PAID" || o.estado === "REWARDED";
    if (filter === "REJECTED") return o.estado === "REJECTED" || o.estado === "FAILED";
    return o.estado === filter;
  }

  function renderOrderActions(o, devSimEnabled) {
    const detailBtn = `<button type="button" class="btn btn-secondary btn-sm" data-detail-ref="${PeyUI.escapeHtml(o.num_ref)}">${PeyIcons.icon("eye", 13)} Detalle</button>`;
    if (o.estado === "PENDING") {
      return `
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${detailBtn}
          ${
            devSimEnabled
              ? `<button type="button" class="btn btn-mint btn-sm" data-sim-ref="${PeyUI.escapeHtml(o.num_ref)}">Simular pago</button>`
              : ""
          }
          <button type="button" class="btn btn-amber btn-sm" data-exp-ref="${PeyUI.escapeHtml(o.num_ref)}">Expirar</button>
        </div>`;
    }
    if (o.estado === "EXPIRED" || o.estado === "FAILED") {
      return `
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${detailBtn}
          <button type="button" class="btn btn-primary btn-sm" data-reissue-ref="${PeyUI.escapeHtml(o.num_ref)}">Reenviar</button>
        </div>`;
    }
    return `
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        ${detailBtn}
        <button type="button" class="btn btn-tertiary btn-sm" data-view-client="${PeyUI.escapeHtml(o.cliente_telefono)}">Cliente →</button>
      </div>`;
  }

  function buildOrdersListHtml(state) {
    const all = state.ordenes || [];
    const q = state.liveSearch.trim().toLowerCase();
    const filtered = all.filter((o) => {
      if (!matchesStatus(o, state.liveStatusFilter)) return false;
      if (state.liveCanalFilter !== "ALL" && o.canal !== state.liveCanalFilter) return false;
      if (!q) return true;
      return (
        String(o.cliente_nombre || "").toLowerCase().includes(q) ||
        String(o.cliente_telefono || "").includes(q) ||
        String(o.num_ref || "").toLowerCase().includes(q) ||
        String(o.concepto || "").toLowerCase().includes(q)
      );
    });

    const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    if (state.livePage > totalPages) state.livePage = totalPages;
    const start = (state.livePage - 1) * PAGE_SIZE;
    const pageRows = filtered.slice(start, start + PAGE_SIZE);

    if (!pageRows.length) {
      return PeyUI.emptyState({
        icon: "activity",
        title: "Sin transacciones con este filtro",
        desc: "Ajusta los filtros de búsqueda o emite un nuevo cobro CoDi.",
      });
    }

    return `
      <div class="table-wrap desktop-orders-table">
        <table class="data-table data-table--compact">
          <thead>
            <tr>
              <th>Cliente</th>
              <th>Referencia</th>
              <th>Método</th>
              <th class="num">Importe</th>
              <th>Estado</th>
              <th>Fecha</th>
              <th>Acciones</th>
            </tr>
          </thead>
          <tbody>
            ${pageRows
              .map(
                (o) => `
              <tr>
                <td>
                  <strong style="color:var(--text-primary);">${PeyUI.escapeHtml(o.cliente_nombre)}</strong>
                  <div class="mono" style="font-size:11.5px;color:var(--text-muted);">${PeyUI.escapeHtml(o.cliente_telefono)}</div>
                </td>
                <td>
                  <span class="mono" style="font-size:12px;color:var(--text-secondary);">${PeyUI.escapeHtml(o.num_ref)}</span>
                  ${o.concepto ? `<div style="font-size:11.5px;color:var(--text-muted);">${PeyUI.escapeHtml(o.concepto)}</div>` : ""}
                </td>
                <td>
                  <div style="display:inline-flex;align-items:center;gap:6px;">
                    <span class="ledger-method-icon">${PeyIcons.icon(o.canal === "QR" ? "qr-code" : "smartphone", 13)}</span>
                    <span style="font-weight:600;color:var(--text-primary);font-size:12.5px;">CoDi ${o.canal}</span>
                  </div>
                </td>
                <td class="num tabular-nums"><strong style="color:var(--text-primary);">${PeyUI.formatMXN(o.monto_mxn)}</strong></td>
                <td>${PeyUI.statusBadge(o.estado)}</td>
                <td style="color:var(--text-secondary);font-size:12.5px;white-space:nowrap;">${PeyUI.formatDateTime(o.date_paid || o.creado_en)}</td>
                <td>${renderOrderActions(o, state.devSimEnabled)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>

      <div class="mobile-orders-list">
        ${pageRows
          .map(
            (o) => `
          <div class="mobile-order-card">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">
              <div>
                <div style="font-weight:700;color:var(--text-primary);">${PeyUI.escapeHtml(o.cliente_nombre)}</div>
                <div class="mono" style="font-size:12px;color:var(--text-muted);">${PeyUI.escapeHtml(o.cliente_telefono)} · ${PeyUI.escapeHtml(o.num_ref)}</div>
              </div>
              <div class="tabular-nums" style="font-weight:700;font-size:16px;color:var(--text-primary);">${PeyUI.formatMXN(o.monto_mxn)}</div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
              <div style="display:flex;gap:6px;align-items:center;">
                ${PeyUI.statusBadge(o.estado)}
                <span class="badge badge-neutral">CoDi ${o.canal}</span>
              </div>
              <span style="font-size:12px;color:var(--text-muted);">${PeyUI.formatDateTime(o.date_paid || o.creado_en)}</span>
            </div>
            <div>${renderOrderActions(o, state.devSimEnabled)}</div>
          </div>`
          )
          .join("")}
      </div>

      ${
        totalPages > 1
          ? `<div style="display:flex;justify-content:space-between;align-items:center;margin-top:16px;padding-top:14px;border-top:1px solid var(--border-subtle);">
              <span style="font-size:13px;color:var(--text-muted);">Mostrando ${start + 1}–${Math.min(start + PAGE_SIZE, filtered.length)} de ${filtered.length}</span>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn btn-secondary btn-sm" id="prevPageBtn" ${state.livePage <= 1 ? "disabled" : ""}>Anterior</button>
                <button type="button" class="btn btn-secondary btn-sm" id="nextPageBtn" ${state.livePage >= totalPages ? "disabled" : ""}>Siguiente</button>
              </div>
            </div>`
          : ""
      }
    `;
  }

  function bindOrderListActions(region, state) {
    const merchantName = state.config?.nombre_negocio || "Sin Culpa Coffee & Bakery";

    region.querySelector("#prevPageBtn")?.addEventListener("click", () => {
      state.livePage = Math.max(1, state.livePage - 1);
      region.innerHTML = buildOrdersListHtml(state);
      bindOrderListActions(region, state);
    });

    region.querySelector("#nextPageBtn")?.addEventListener("click", () => {
      state.livePage += 1;
      region.innerHTML = buildOrdersListHtml(state);
      bindOrderListActions(region, state);
    });

    region.querySelectorAll("[data-detail-ref]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ord = (state.ordenes || []).find((x) => x.num_ref === btn.dataset.detailRef);
        if (!ord) return;
        PeyUI.openOrderDetailModal(ord, merchantName, {
          onViewClient: (tel) => {
            state.selectedPhone = tel;
            global.PeyApp.navigate("customers");
            global.PeyApp.loadClient(tel);
          },
        });
      });
    });

    region.querySelectorAll("[data-sim-ref]").forEach((btn) => {
      btn.addEventListener("click", () => global.PeyApp.simulateOrderPayment(btn.dataset.simRef));
    });
    region.querySelectorAll("[data-exp-ref]").forEach((btn) => {
      btn.addEventListener("click", () => global.PeyApp.expireOrder(btn.dataset.expRef));
    });
    region.querySelectorAll("[data-reissue-ref]").forEach((btn) => {
      btn.addEventListener("click", () => global.PeyApp.reissueOrder(btn.dataset.reissueRef));
    });
    region.querySelectorAll("[data-view-client]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedPhone = btn.dataset.viewClient;
        global.PeyApp.navigate("customers");
        global.PeyApp.loadClient(btn.dataset.viewClient);
      });
    });
  }

  function renderLivePayments(container, state) {
    const all = state.ordenes || [];
    const approved = all.filter((o) => o.estado === "PAID" || o.estado === "REWARDED");
    const pending = all.filter((o) => o.estado === "PENDING");
    const expired = all.filter((o) => o.estado === "EXPIRED");
    const rejected = all.filter((o) => o.estado === "REJECTED" || o.estado === "FAILED");
    const totalCollected = approved.reduce((acc, o) => acc + Number(o.monto_mxn || 0), 0);

    const wsPill =
      state.wsStatus === "connected"
        ? `<span class="badge badge-mint"><span class="badge-dot"></span>Stream en vivo</span>`
        : `<button type="button" class="badge badge-amber" id="btnLiveWsReconnect" style="cursor:pointer;"><span class="badge-dot"></span>WS ${PeyUI.escapeHtml(state.wsStatus)} · Reconectar</button>`;

    container.innerHTML = `
      <div class="view-header">
        <div>
          <h2 class="view-title">Pagos en vivo</h2>
          <p class="view-desc">Centro operativo en tiempo real con inspección de webhooks y control de cobros CoDi.</p>
        </div>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
          ${wsPill}
          <button type="button" class="btn btn-secondary" id="btnRefreshOrders">
            ${PeyIcons.icon("refresh", 15)} Actualizar
          </button>
          <button type="button" class="btn btn-primary" data-nav="charge">
            ${PeyIcons.icon("qr-code", 15)} Nuevo cobro
          </button>
        </div>
      </div>

      <!-- 5 Summary Telemetry Cells -->
      <div class="live-editorial-strip">
        <div class="live-editorial-cell" style="--cell-accent:var(--electric-blue);">
          <div class="mini-kpi-label">Total cobros</div>
          <div class="mini-kpi-val tabular-nums">${all.length}</div>
        </div>
        <div class="live-editorial-cell" style="--cell-accent:var(--turquoise);">
          <div class="mini-kpi-label">Importe aprobado</div>
          <div class="mini-kpi-val tabular-nums" style="color:var(--turquoise);">${PeyUI.formatMXN(totalCollected)}</div>
        </div>
        <div class="live-editorial-cell" style="--cell-accent:var(--mint);">
          <div class="mini-kpi-label">Aprobados</div>
          <div class="mini-kpi-val tabular-nums" style="color:var(--mint);">${approved.length}</div>
        </div>
        <div class="live-editorial-cell" style="--cell-accent:var(--amber);">
          <div class="mini-kpi-label">Pendientes</div>
          <div class="mini-kpi-val tabular-nums" style="color:var(--amber);">${pending.length}</div>
        </div>
        <div class="live-editorial-cell" style="--cell-accent:var(--danger);">
          <div class="mini-kpi-label">Exp. / Rechaz.</div>
          <div class="mini-kpi-val tabular-nums" style="color:var(--danger);">${expired.length + rejected.length}</div>
        </div>
      </div>

      <section class="card card--obsidian">
        <div class="filters-bar" style="margin-bottom:16px;">
          <div class="segmented" role="tablist" aria-label="Filtrar por estado" style="flex-wrap:wrap;">
            <button type="button" class="segmented-btn ${state.liveStatusFilter === "ALL" ? "is-active" : ""}" data-status-filter="ALL">Todos (${all.length})</button>
            <button type="button" class="segmented-btn ${state.liveStatusFilter === "APPROVED" ? "is-active" : ""}" data-status-filter="APPROVED">Aprobadas (${approved.length})</button>
            <button type="button" class="segmented-btn ${state.liveStatusFilter === "PENDING" ? "is-active" : ""}" data-status-filter="PENDING">Pendientes (${pending.length})</button>
            <button type="button" class="segmented-btn ${state.liveStatusFilter === "EXPIRED" ? "is-active" : ""}" data-status-filter="EXPIRED">Expiradas (${expired.length})</button>
            <button type="button" class="segmented-btn ${state.liveStatusFilter === "REJECTED" ? "is-active" : ""}" data-status-filter="REJECTED">Rechazadas (${rejected.length})</button>
          </div>

          <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;flex:1;justify-content:flex-end;">
            <div class="input-icon-wrap" style="min-width:210px;max-width:290px;flex:1;">
              <span class="input-icon">${PeyIcons.icon("search", 15)}</span>
              <input id="liveSearchInput" class="input" type="search" placeholder="Buscar cliente, teléfono, concepto o REF..." value="${PeyUI.escapeHtml(state.liveSearch)}" />
            </div>
            <select id="liveCanalSelect" class="select" style="width:auto;min-width:130px;" aria-label="Filtrar por canal">
              <option value="ALL" ${state.liveCanalFilter === "ALL" ? "selected" : ""}>Canal: Todos</option>
              <option value="PN" ${state.liveCanalFilter === "PN" ? "selected" : ""}>Push (PN)</option>
              <option value="QR" ${state.liveCanalFilter === "QR" ? "selected" : ""}>Código QR</option>
            </select>
          </div>
        </div>

        <div id="liveOrdersRegion">${buildOrdersListHtml(state)}</div>
      </section>
    `;

    const listRegion = container.querySelector("#liveOrdersRegion");
    bindOrderListActions(listRegion, state);

    container.querySelector("#btnLiveWsReconnect")?.addEventListener("click", () => global.PeyApp.connectWs());
    container.querySelector("#btnRefreshOrders")?.addEventListener("click", () => global.PeyApp.refreshOrders());

    container.querySelectorAll("[data-status-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.liveStatusFilter = btn.dataset.statusFilter;
        state.livePage = 1;
        PeyState.notify("live-filter");
      });
    });

    container.querySelector("#liveSearchInput")?.addEventListener("input", (e) => {
      state.liveSearch = e.target.value;
      state.livePage = 1;
      listRegion.innerHTML = buildOrdersListHtml(state);
      bindOrderListActions(listRegion, state);
    });

    container.querySelector("#liveCanalSelect")?.addEventListener("change", (e) => {
      state.liveCanalFilter = e.target.value;
      state.livePage = 1;
      listRegion.innerHTML = buildOrdersListHtml(state);
      bindOrderListActions(listRegion, state);
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.live = renderLivePayments;
})(window);
