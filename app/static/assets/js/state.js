/* ==========================================================================
   PeyPoints 2.0 — Centralized Reactive Application State
   ========================================================================== */

(function (global) {
  const PRESETS = {
    VISITS: {
      visitas_meta: 5,
      monto_minimo_ticket: 0.01,
      premio_descripcion: "Bebida Gratis de 12 oz",
    },
    POINTS: {
      porcentaje_cashback: 0.1,
    },
    SPEND_GOAL: {
      meta_mxn: 200.0,
      premio_descripcion: "Bono de $50 MXN en mostrador",
    },
    MEMBERSHIP: {
      umbral_plata: 3,
      umbral_oro: 6,
    },
  };

  const state = {
    role: "admin", // 'admin' | 'client'
    route: "overview", // overview | charge | live | customers | loyalty | audit | wallet | settings
    loading: true,
    apiStatus: "checking", // checking | ok | error
    health: null,
    wsStatus: "disconnected", // connecting | connected | disconnected | error
    wsUrl: "",
    wsLogs: [],
    config: null,
    productos: [],
    ordenes: [],
    // Overview filters
    periodDays: 30, // 7 | 30 | 365
    overviewMetric: "ventas", // ventas | cobros | ahorro
    // Charge module state
    selectedProductId: "prod-latte",
    chargeCanal: "PN",
    chargeTelefono: "7221234567",
    chargeNombre: "Mauricio Martínez",
    chargeMonto: 65.0,
    chargeConcepto: "Latte Sin Culpa",
    chargeExpSeconds: 360,
    chargeSubmitting: false,
    activeOrder: null,
    // Live payments filters
    liveSearch: "",
    liveStatusFilter: "ALL", // ALL | APPROVED | PENDING | EXPIRED | REJECTED
    liveCanalFilter: "ALL", // ALL | PN | QR
    livePage: 1,
    // Customers & Wallet
    clientes: [],
    empresasAfiliadas: [],
    customerSearch: "",
    customerSegment: "ALL", // ALL | VIP | COUPONS | ACTIVE | NEW
    selectedPhone: "7221234567",
    clientData: null,
    clientError: null,
    clientLoading: false,
    walletCouponTab: "AVAILABLE", // AVAILABLE | HISTORY
    lastRewardPhone: null,
    // Loyalty builder draft
    loyaltyDraft: null,
    // Audit logs & calculator
    auditLogs: [],
    auditLoading: false,
    auditTypeFilter: "ALL",
    auditStatusFilter: "ALL",
    auditSearch: "",
    calcTicket: 85,
    calcMonthlyTx: 450,
    // Dev simulation availability
    devSimEnabled: true,
  };

  const listeners = new Set();

  function subscribe(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  function notify(reason = "update") {
    listeners.forEach((fn) => fn(state, reason));
  }

  function getKnownClients() {
    if (Array.isArray(state.clientes) && state.clientes.length) {
      return state.clientes.map((c) => ({
        telefono: c.telefono,
        nombre: c.nombre,
        nivel_vip: c.nivel_vip,
        cupones_disponibles: c.cupones_disponibles,
      }));
    }
    const map = new Map();
    for (const o of state.ordenes) {
      if (o.cliente_telefono && !map.has(o.cliente_telefono)) {
        map.set(o.cliente_telefono, {
          telefono: o.cliente_telefono,
          nombre: o.cliente_nombre || `Cliente ${o.cliente_telefono.slice(-4)}`,
        });
      }
    }
    return Array.from(map.values());
  }

  global.PeyState = {
    PRESETS,
    state,
    subscribe,
    notify,
    getKnownClients,
  };
})(window);
