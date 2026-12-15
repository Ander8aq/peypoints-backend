/* ==========================================================================
   PeyPoints 2.0 — Main Controller, Router & WebSocket Orchestrator
   ========================================================================== */

(function (global) {
  const OPERATION_NAV = [
    { id: "overview", label: "Resumen", icon: "home" },
    { id: "charge", label: "Cobrar", icon: "qr-code" },
    { id: "live", label: "Pagos en vivo", icon: "activity", badgeKey: "pendingCount" },
    { id: "customers", label: "Clientes", icon: "users" },
  ];

  const LOYALTY_AUDIT_NAV = [
    { id: "loyalty", label: "Programa de lealtad", icon: "heart" },
    { id: "audit", label: "Auditoría técnica", icon: "shield-check" },
    { id: "settings", label: "Configuración", icon: "settings" },
  ];

  const ROUTE_LABELS = {
    overview: "Resumen",
    charge: "Cobrar",
    live: "Pagos en vivo",
    customers: "Clientes",
    loyalty: "Programa de lealtad",
    audit: "Auditoría técnica",
    wallet: "Tarjeta cliente",
    settings: "Configuración",
  };

  const CLIENT_NAV = [{ id: "wallet", label: "Mi tarjeta digital", icon: "wallet" }];

  const MOBILE_TABS = [
    { id: "overview", label: "Resumen", icon: "home" },
    { id: "charge", label: "Cobrar", icon: "qr-code" },
    { id: "live", label: "Pagos", icon: "activity" },
    { id: "customers", label: "Clientes", icon: "users" },
    { id: "wallet", label: "Tarjeta", icon: "wallet" },
  ];

  function renderNavItems(list, pendingCount, activeRoute) {
    return list
      .map((item) => {
        const badge =
          item.badgeKey === "pendingCount" && pendingCount > 0
            ? `<span class="nav-badge">${pendingCount}</span>`
            : "";
        return `
        <button type="button" class="nav-item ${activeRoute === item.id ? "is-active" : ""}" data-nav="${item.id}" data-tooltip="${item.label}">
          ${PeyIcons.icon(item.icon, 17)}
          <span>${item.label}</span>
          ${badge}
        </button>`;
      })
      .join("");
  }

  function renderSidebarNav() {
    const { state } = PeyState;
    const primaryEl = document.getElementById("sidebarPrimaryNav");
    const loyaltyGroupEl = document.getElementById("sidebarLoyaltyNav");
    const loyaltyLabelEl = document.getElementById("sidebarLoyaltyLabel");
    if (!primaryEl) return;

    const pendingCount = (state.ordenes || []).filter((o) => o.estado === "PENDING").length;
    if (state.role === "client") {
      primaryEl.innerHTML = renderNavItems(CLIENT_NAV, 0, state.route);
      if (loyaltyGroupEl) loyaltyGroupEl.innerHTML = "";
      if (loyaltyLabelEl) loyaltyLabelEl.style.display = "none";
    } else {
      primaryEl.innerHTML = renderNavItems(OPERATION_NAV, pendingCount, state.route);
      if (loyaltyGroupEl) loyaltyGroupEl.innerHTML = renderNavItems(LOYALTY_AUDIT_NAV, 0, state.route);
      if (loyaltyLabelEl) loyaltyLabelEl.style.display = "block";
    }

    // Role switcher buttons (both sidebar & header)
    document.querySelectorAll("[data-role]").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.role === state.role);
    });

    // Compact status pills in sidebar footer
    const apiDot = document.getElementById("sidebarApiDot");
    const apiLabel = document.getElementById("sidebarApiLabel");
    const wsDot = document.getElementById("sidebarWsDot");
    const wsLabel = document.getElementById("sidebarWsLabel");

    if (apiDot && apiLabel) {
      apiDot.className = `status-dot ${state.apiStatus === "ok" ? "is-ok" : state.apiStatus === "error" ? "is-err" : ""}`;
      apiLabel.textContent =
        state.apiStatus === "ok"
          ? `API ${(state.health?.pey_mode || "ok").toUpperCase()}`
          : state.apiStatus === "checking"
            ? "API..."
            : "API off";
    }
    if (wsDot && wsLabel) {
      wsDot.className = `status-dot ${state.wsStatus === "connected" ? "is-ok" : state.wsStatus === "error" || state.wsStatus === "disconnected" ? "is-err" : ""}`;
      wsLabel.textContent =
        state.wsStatus === "connected"
          ? "WebSocket en vivo"
          : state.wsStatus === "connecting"
            ? "WS conectando"
            : "WS off";
    }
  }

  function renderMobileBottomNav() {
    const { state } = PeyState;
    const bar = document.getElementById("mobileBottomNav");
    if (!bar) return;
    const tabs = state.role === "client" ? CLIENT_NAV : MOBILE_TABS;
    bar.style.gridTemplateColumns = `repeat(${tabs.length}, 1fr)`;
    bar.innerHTML = tabs
      .map(
        (t) => `
      <button type="button" class="mobile-nav-btn ${state.route === t.id ? "is-active" : ""}" data-nav="${t.id}">
        ${PeyIcons.icon(t.icon, 18)}
        <span>${t.label}</span>
      </button>`
      )
      .join("");
  }

  function renderTopbar() {
    const { state } = PeyState;
    const titleEl = document.getElementById("topbarMerchantTitle");
    const crumbEl = document.getElementById("topbarCrumb");
    const modePill = document.getElementById("topbarModePill");
    const notifBtn = document.getElementById("topbarNotifBtn");
    const notifText = document.getElementById("topbarNotifText");

    const merchant = state.config?.nombre_negocio || "Sin Culpa Coffee & Bakery";
    if (titleEl) {
      titleEl.textContent = merchant;
    }
    if (crumbEl) {
      const routeTitle = ROUTE_LABELS[state.route] || "Resumen";
      crumbEl.textContent = state.role === "client" ? "Vista Cliente" : routeTitle;
    }
    if (modePill) {
      const modeText = state.health?.pey_mode ? `CoDi · ${state.health.pey_mode.toUpperCase()}` : "CoDi";
      modePill.innerHTML = `<span class="badge-dot"></span>${modeText}`;
      modePill.className = `badge ${state.apiStatus === "ok" ? "badge-mint" : "badge-amber"}`;
    }
    if (notifBtn && notifText) {
      const pendingCount = (state.ordenes || []).filter((o) => o.estado === "PENDING").length;
      const paidEvents = (state.wsLogs || []).filter((e) => e.isPaid).length;
      if (pendingCount > 0) {
        notifText.textContent = `${pendingCount} pendiente${pendingCount > 1 ? "s" : ""}`;
        notifBtn.style.borderColor = "rgba(167, 123, 255, 0.35)";
        notifBtn.style.color = "#A77BFF";
      } else if (paidEvents > 0) {
        notifText.textContent = `${paidEvents} evento${paidEvents > 1 ? "s" : ""} en vivo`;
        notifBtn.style.borderColor = "rgba(52, 211, 153, 0.35)";
        notifBtn.style.color = "#34D399";
      } else {
        notifText.textContent = "Sin pendientes";
        notifBtn.style.borderColor = "";
        notifBtn.style.color = "";
      }
    }
  }

  let lastRenderedRoute = null;

  function renderActiveView() {
    const { state } = PeyState;
    const outlet = document.getElementById("viewOutlet");
    if (!outlet) return;

    renderSidebarNav();
    renderMobileBottomNav();
    renderTopbar();

    if (state.loading) {
      outlet.innerHTML = `<div class="grid grid-4">${PeyUI.skeletonCards(4)}</div>`;
      return;
    }

    const viewFn = global.PeyViews?.[state.route] || global.PeyViews?.overview;
    if (viewFn) {
      viewFn(outlet, state);
      if (lastRenderedRoute !== state.route) {
        lastRenderedRoute = state.route;
        outlet.classList.remove("view-stage-enter");
        void outlet.offsetWidth;
        outlet.classList.add("view-stage-enter");
        PeyUI.animateCounters(outlet);
      }
    }
  }

  function closeMobileDrawer() {
    document.getElementById("appSidebar")?.classList.remove("is-open");
    document.getElementById("sidebarBackdrop")?.classList.remove("is-open");
  }

  function navigate(routeId) {
    const { state } = PeyState;
    if (state.role === "client" && routeId !== "wallet") {
      routeId = "wallet";
    }
    state.route = routeId;
    if (window.location.hash !== `#/${routeId}`) {
      history.replaceState(null, "", `#/${routeId}`);
    }
    closeMobileDrawer();
    renderActiveView();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function setRole(nextRole) {
    const { state } = PeyState;
    state.role = nextRole === "client" ? "client" : "admin";
    state.route = state.role === "client" ? "wallet" : "overview";
    history.replaceState(null, "", `#/${state.route}`);
    closeMobileDrawer();
    renderActiveView();
  }

  async function refreshOrders() {
    try {
      PeyState.state.ordenes = await PeyAPI.getOrdenes(100);
      // Sync activeOrder if present
      if (PeyState.state.activeOrder) {
        const match = PeyState.state.ordenes.find(
          (o) => o.num_ref === PeyState.state.activeOrder.num_ref
        );
        if (match) {
          PeyState.state.activeOrder = { ...PeyState.state.activeOrder, ...match };
        }
      }
      PeyState.notify("orders-loaded");
    } catch (err) {
      PeyUI.showToast({ title: "Error al cargar órdenes", message: err.message, type: "error" });
    }
  }

  async function refreshClientes() {
    try {
      PeyState.state.clientes = await PeyAPI.getClientes();
      PeyState.notify("clientes-loaded");
    } catch (_) {}
  }

  async function refreshAudit() {
    const { state } = PeyState;
    state.auditLoading = true;
    try {
      state.auditLogs = await PeyAPI.getAuditoria({
        tipo: state.auditTypeFilter,
        estado: state.auditStatusFilter,
        q: state.auditSearch,
        limit: 100,
      });
    } catch (_) {
    } finally {
      state.auditLoading = false;
      PeyState.notify("audit-loaded");
    }
  }

  async function loadClient(telefono) {
    const { state } = PeyState;
    const tel = PeyUI.normalizePhone(telefono || state.selectedPhone);
    if (!tel) return;
    state.clientLoading = true;
    state.clientError = null;
    PeyState.notify("client-loading");
    try {
      state.clientData = await PeyAPI.getCliente(tel);
      state.clientError = null;
    } catch (err) {
      state.clientData = null;
      state.clientError = err.message;
    } finally {
      state.clientLoading = false;
      PeyState.notify("client-loaded");
    }
  }

  async function simulateOrderPayment(numRef) {
    try {
      const res = await PeyAPI.simularPago(numRef);
      pushWsLog("SIMULADOR WEBHOOK FIRMADO", {
        num_ref: res.num_ref,
        signature: res.webhook_signature,
        ack: res.ack,
      });
      await Promise.all([refreshOrders(), refreshClientes(), refreshAudit()]);
      if (PeyState.state.selectedPhone) {
        await loadClient(PeyState.state.selectedPhone);
      }
    } catch (err) {
      if (err.status === 403) {
        PeyState.state.devSimEnabled = false;
        PeyState.notify("dev-disabled");
      }
      PeyUI.showToast({ title: "No se pudo simular pago", message: err.message, type: "error" });
    }
  }

  async function expireOrder(numRef) {
    try {
      await PeyAPI.expirarOrden(numRef);
      PeyUI.showToast({ title: "Orden expirada", message: numRef, type: "warn" });
      await Promise.all([refreshOrders(), refreshAudit()]);
    } catch (err) {
      PeyUI.showToast({ title: "Error al expirar", message: err.message, type: "error" });
    }
  }

  async function reissueOrder(numRef) {
    try {
      const res = await PeyAPI.reenviarOrden(numRef);
      if (PeyState.state.activeOrder && PeyState.state.activeOrder.num_ref === numRef) {
        PeyState.state.activeOrder = {
          ...PeyState.state.activeOrder,
          estado: res.estado,
          pey_transaction_id: res.nuevo_pey_transaction_id,
          qr_data: res.qr_data,
        };
      }
      pushWsLog("ORDEN REEMITIDA", res);
      PeyUI.showToast({ title: "Cobro reenviado", message: `Nueva TX: ${res.nuevo_pey_transaction_id}`, type: "success" });
      await Promise.all([refreshOrders(), refreshAudit()]);
    } catch (err) {
      PeyUI.showToast({ title: "Error al reenviar", message: err.message, type: "error" });
    }
  }

  async function redeemCoupon(codigo) {
    try {
      const res = await PeyAPI.canjearCupon(codigo);
      pushWsLog("CUPÓN CANJEADO", res, true);
      PeyUI.showToast({
        title: "Cupón canjeado",
        message: `${res.codigo_cupon} — ${res.descripcion}`,
        type: "success",
      });
      await Promise.all([
        loadClient(PeyState.state.selectedPhone),
        refreshClientes(),
        refreshAudit(),
      ]);
    } catch (err) {
      PeyUI.showToast({ title: "Error al canjear", message: err.message, type: "error" });
    }
  }

  function pushWsLog(tag, data, isPaid = false) {
    const entry = {
      tag,
      data,
      isPaid,
      time: new Date().toLocaleTimeString("es-MX"),
    };
    PeyState.state.wsLogs = [entry, ...PeyState.state.wsLogs].slice(0, 60);
    PeyState.notify("ws-log");
  }

  function connectWs() {
    PeyAPI.connectWebSocket({
      onStatus: (status, url) => {
        PeyState.state.wsStatus = status;
        PeyState.state.wsUrl = url;
        renderSidebarNav();
        if (PeyState.state.route === "audit") renderActiveView();
      },
      onMessage: async (parsed) => {
        const evt = parsed.evento || "EVENTO";
        const isPaid = evt === "PAGO_CONFIRMADO";
        pushWsLog(evt, parsed.data || parsed, isPaid);

        if (isPaid && parsed.data) {
          const d = parsed.data;
          if (PeyState.state.activeOrder && PeyState.state.activeOrder.num_ref === d.num_ref) {
            PeyState.state.activeOrder = {
              ...PeyState.state.activeOrder,
              estado: d.estado || "REWARDED",
              beneficio_otorgado: d.beneficio_otorgado,
              ahorro_comision_mxn: d.ahorro_comision_mxn,
              nuevo_cupon: d.nuevo_cupon,
            };
          }
          PeyUI.showToast({
            title: `Pago CoDi confirmado · ${PeyUI.formatMXN(d.monto_mxn)}`,
            message: d.beneficio_otorgado || `${d.cliente} (${d.num_ref})`,
            type: "success",
            duration: 5500,
          });
          await Promise.all([refreshOrders(), refreshClientes(), refreshAudit()]);
          const matchedOrder = (PeyState.state.ordenes || []).find((o) => o.num_ref === d.num_ref);
          const resolvedPhone = d.telefono || matchedOrder?.cliente_telefono || null;
          if (resolvedPhone) {
            PeyState.state.lastRewardPhone = resolvedPhone;
            setTimeout(() => {
              if (PeyState.state.lastRewardPhone === resolvedPhone) {
                PeyState.state.lastRewardPhone = null;
              }
            }, 3500);
            PeyState.state.selectedPhone = resolvedPhone;
            await loadClient(resolvedPhone);
          }
        } else if (
          evt === "ORDEN_EXPIRADA" ||
          evt === "ORDEN_RECHAZADA" ||
          evt === "ORDEN_REEMITIDA" ||
          evt === "CUPON_CANJEADO"
        ) {
          if (evt === "ORDEN_RECHAZADA" && parsed.data?.num_ref) {
            PeyUI.showToast({
              title: "Pago rechazado por CoDi",
              message: `Referencia ${parsed.data.num_ref}`,
              type: "error",
            });
          }
          await Promise.all([refreshOrders(), refreshClientes(), refreshAudit()]);
        } else if (evt === "CONFIG_ACTUALIZADA") {
          try {
            PeyState.state.config = await PeyAPI.getNegocioConfig();
          } catch (_) {}
          await refreshAudit();
        }
      },
    });
  }

  function sendWsPing() {
    const ok = PeyAPI.sendPing();
    if (!ok) {
      PeyUI.showToast({
        title: "WebSocket desconectado",
        message: "Reconecta primero antes de enviar ping.",
        type: "warn",
      });
      return;
    }
    pushWsLog("CLIENT -> SERVER", "ping");
  }

  function showLoginScreen(message) {
    if (document.getElementById("authOverlay")) {
      const m = document.getElementById("authMsg");
      if (m && message) m.textContent = message;
      return;
    }
    const ov = document.createElement("div");
    ov.id = "authOverlay";
    ov.style.cssText =
      "position:fixed;inset:0;z-index:9999;display:flex;align-items:center;justify-content:center;background:rgba(10,7,19,0.94);padding:20px;";
    ov.innerHTML = `
      <form id="authForm" class="card card--elevated" style="width:100%;max-width:380px;display:flex;flex-direction:column;gap:14px;" autocomplete="on">
        <div style="display:flex;align-items:center;gap:10px;">
          <img class="brand-logo" src="assets/img/logo.png" alt="" width="38" height="38" />
          <div>
            <h2 class="view-title" style="font-size:1.2rem;">PeyPoints</h2>
            <p class="view-desc" style="margin:0;">Inicia sesión para continuar</p>
          </div>
        </div>
        <div class="field">
          <label class="field-label" for="authUser">Usuario</label>
          <input id="authUser" class="input" type="text" autocomplete="username" required />
        </div>
        <div class="field">
          <label class="field-label" for="authPass">Contraseña</label>
          <input id="authPass" class="input" type="password" autocomplete="current-password" required />
        </div>
        <p id="authMsg" style="font-size:12.5px;color:var(--danger,#ff6b6b);min-height:16px;margin:0;"></p>
        <button type="submit" class="btn btn-primary btn-block" id="authSubmit">Entrar</button>
      </form>`;
    document.body.appendChild(ov);
    const msg = ov.querySelector("#authMsg");
    if (message) msg.textContent = message;
    ov.querySelector("#authForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = ov.querySelector("#authSubmit");
      btn.disabled = true;
      msg.textContent = "";
      try {
        await PeyAPI.login(ov.querySelector("#authUser").value, ov.querySelector("#authPass").value);
        ov.remove();
        await bootstrap();
      } catch (err) {
        msg.textContent = err.message || "No se pudo iniciar sesión.";
        btn.disabled = false;
      }
    });
    ov.querySelector("#authUser").focus();
  }

  async function bootstrap() {
    const { state } = PeyState;
    if (!PeyAPI.isAuthenticated()) {
      state.loading = false;
      renderActiveView();
      showLoginScreen();
      return;
    }
    state.loading = true;
    state.apiStatus = "checking";
    renderActiveView();

    const authUser = PeyAPI.getAuthUser ? PeyAPI.getAuthUser() : null;
    const isClientOnly = authUser?.rol === "CLIENTE";

    if (isClientOnly) {
      state.role = "client";
      state.route = "wallet";
      if (authUser.telefono) state.selectedPhone = authUser.telefono;
    } else {
      connectWs();
    }

    try {
      const [health, productos, ordenes, config, clientes, auditLogs, empresasAfiliadas] =
        await Promise.all([
          PeyAPI.health(),
          PeyAPI.getProductos(),
          isClientOnly ? Promise.resolve([]) : PeyAPI.getOrdenes(100),
          PeyAPI.getNegocioConfig(),
          isClientOnly ? Promise.resolve([]) : PeyAPI.getClientes().catch(() => []),
          isClientOnly ? Promise.resolve([]) : PeyAPI.getAuditoria({ limit: 100 }).catch(() => []),
          PeyAPI.getEmpresasAfiliadas().catch(() => []),
        ]);
      state.health = health;
      state.apiStatus = "ok";
      state.productos = productos;
      state.ordenes = ordenes;
      state.config = config;
      state.empresasAfiliadas = empresasAfiliadas;
      state.clientes = PeyAPI.normalizeClientesList
        ? PeyAPI.normalizeClientesList(clientes, ordenes)
        : clientes;
      state.auditLogs =
        Array.isArray(auditLogs) && auditLogs.length
          ? auditLogs
          : isClientOnly
            ? []
            : await PeyAPI.getAuditoria({ limit: 100 }).catch(() => []);
      state.devSimEnabled = health.pey_mode === "mock";

      if (state.clientes.length && !state.clientes.some((c) => c.telefono === state.selectedPhone)) {
        state.selectedPhone = state.clientes[0].telefono;
      }

      if (productos.length) {
        const defaultProd = productos[1] || productos[0];
        state.selectedProductId = defaultProd.id;
        state.chargeMonto = defaultProd.precio_mxn;
        state.chargeConcepto = defaultProd.nombre;
      }
    } catch (err) {
      state.apiStatus = "error";
      PeyUI.showToast({
        title: "No se pudo conectar con el servidor",
        message: `${PeyAPI.getBaseUrl()} — ${err.message}`,
        type: "error",
      });
    } finally {
      state.loading = false;
      renderActiveView();
    }

    await loadClient(state.selectedPhone);
  }

  function initDomEvents() {
    // Route delegation
    document.addEventListener("click", (e) => {
      const navTarget = e.target.closest("[data-nav]");
      if (navTarget) {
        navigate(navTarget.dataset.nav);
        return;
      }
      const roleTarget = e.target.closest("[data-role]");
      if (roleTarget) {
        setRole(roleTarget.dataset.role);
      }
    });

    document.getElementById("mobileMenuBtn")?.addEventListener("click", () => {
      document.getElementById("appSidebar")?.classList.add("is-open");
      document.getElementById("sidebarBackdrop")?.classList.add("is-open");
    });

    document.getElementById("sidebarBackdrop")?.addEventListener("click", closeMobileDrawer);
    document.getElementById("topbarLogoutBtn")?.addEventListener("click", () => PeyAPI.logout());

    // Subscribe view updates
    let rafPending = false;
    PeyState.subscribe(() => {
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        renderActiveView();
      });
    });

    // Hash route initialization
    const hash = window.location.hash.replace(/^#\/?/, "").trim();
    const validRoutes = ["overview", "charge", "live", "customers", "loyalty", "audit", "wallet", "settings"];
    if (validRoutes.includes(hash)) {
      PeyState.state.route = hash;
      if (hash === "wallet" && window.location.search.includes("role=client")) {
        PeyState.state.role = "client";
      }
    }
  }

  window.addEventListener("peypoints:auth-required", () => {
    showLoginScreen("Tu sesión terminó. Inicia sesión de nuevo.");
  });

  window.addEventListener("DOMContentLoaded", () => {
    initDomEvents();
    bootstrap();
  });

  global.PeyApp = {
    bootstrap,
    navigate,
    setRole,
    refreshOrders,
    refreshClientes,
    refreshAudit,
    loadClient,
    simulateOrderPayment,
    expireOrder,
    reissueOrder,
    redeemCoupon,
    connectWs,
    sendWsPing,
  };
})(window);
