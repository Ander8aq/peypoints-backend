/* ==========================================================================
   PeyPoints 2.0 — API & WebSocket Client (v2.0 JWT/RBAC & Schema Compatible)
   ========================================================================== */

(function (global) {
  const LS_TOKEN = "peypoints_jwt_token";
  const LS_EXP = "peypoints_jwt_exp";
  const LS_USER = "peypoints_jwt_user";
  const LS_AUTH_BASE = "peypoints_jwt_base";
  const LS_REDEEMED = "peypoints_redeemed_coupons";

  function detectInitialBaseUrl() {
    const saved = localStorage.getItem("peypoints_base_url");
    if (saved) return saved.replace(/\/+$/, "");
    if (window.location.hostname === "hackathon.atomsdemo.com") {
      return "https://api-hackathon.atomsdemo.com";
    }
    if (window.location.hostname === "peypoints.atomstech.info") {
      return "https://api-peypoints.atomstech.info";
    }
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      return window.location.origin;
    }
    return "http://localhost:8000";
  }

  let baseUrl = detectInitialBaseUrl();
  let ws = null;
  let wsSeq = 0;
  let reconnectTimer = null;
  let manualClose = false;
  let authPromise = null;

  function getBaseUrl() {
    return baseUrl;
  }

  function clearAuth() {
    localStorage.removeItem(LS_TOKEN);
    localStorage.removeItem(LS_EXP);
    localStorage.removeItem(LS_USER);
    localStorage.removeItem(LS_AUTH_BASE);
  }

  function getToken() {
    const storedBase = localStorage.getItem(LS_AUTH_BASE);
    if (storedBase && storedBase !== baseUrl) {
      clearAuth();
      return null;
    }
    const token = localStorage.getItem(LS_TOKEN);
    const exp = Number(localStorage.getItem(LS_EXP) || 0);
    if (!token || !exp || Date.now() >= exp - 60000) {
      return null;
    }
    return token;
  }

  function getAuthUser() {
    if (!getToken()) return null;
    try {
      const raw = localStorage.getItem(LS_USER);
      return raw ? JSON.parse(raw) : null;
    } catch (_) {
      return null;
    }
  }

  function saveAuth(data) {
    if (!data || !data.access_token) return null;
    const expiresInSec = Number(data.expires_in || 28800);
    localStorage.setItem(LS_TOKEN, data.access_token);
    localStorage.setItem(LS_EXP, String(Date.now() + expiresInSec * 1000));
    localStorage.setItem(LS_AUTH_BASE, baseUrl);
    if (data.usuario) {
      localStorage.setItem(LS_USER, JSON.stringify(data.usuario));
    }
    return data.access_token;
  }

  async function login(username, password) {
    const res = await fetch(`${baseUrl}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: String(username || "").trim(), password: String(password || "") }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = typeof data.detail === "string" ? data.detail : `Error de autenticación (${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      err.payload = data;
      throw err;
    }
    saveAuth(data);
    return data;
  }

  function notifyAuthRequired() {
    window.dispatchEvent(new CustomEvent("peypoints:auth-required"));
  }

  function logout() {
    clearAuth();
    notifyAuthRequired();
  }

  // Sin auto-login: solo devuelve el token vigente; si no hay sesion pide login real.
  async function ensureAuthenticated(force = false) {
    if (force) clearAuth();
    const existing = getToken();
    if (existing) return existing;
    notifyAuthRequired();
    return null;
  }

  function setBaseUrl(nextUrl) {
    const clean = String(nextUrl || "").trim().replace(/\/+$/, "");
    const next = clean || "http://localhost:8000";
    if (next !== baseUrl) {
      baseUrl = next;
      clearAuth();
    }
    localStorage.setItem("peypoints_base_url", baseUrl);
    return baseUrl;
  }

  function resetBaseUrl() {
    localStorage.removeItem("peypoints_base_url");
    const next = detectInitialBaseUrl();
    if (next !== baseUrl) {
      baseUrl = next;
      clearAuth();
    }
    return baseUrl;
  }

  function sanitizeSafeText(str, maxLen = 120, maxWords = 0) {
    let cleaned = String(str || "")
      .replace(/\+/g, " y ")
      .replace(/[<>]/g, "")
      .replace(/\s+/g, " ")
      .trim();
    if (maxWords > 0) {
      cleaned = cleaned.split(" ").slice(0, maxWords).join(" ");
    }
    if (maxLen > 0 && cleaned.length > maxLen) {
      cleaned = cleaned.slice(0, maxLen).trim();
    }
    return cleaned;
  }

  function sanitizeReglaJson(regla) {
    if (!regla || typeof regla !== "object") return {};
    const out = {};
    for (const [k, v] of Object.entries(regla)) {
      if (typeof v === "string") {
        out[k] = sanitizeSafeText(v, 120);
      } else {
        out[k] = v;
      }
    }
    return out;
  }

  function readRedeemedCache() {
    try {
      const raw = localStorage.getItem(LS_REDEEMED);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
      return [];
    }
  }

  function recordRedeemedCoupon(coupon, telefono = null) {
    if (!coupon || !coupon.codigo_cupon) return;
    const list = readRedeemedCache().filter((x) => x.codigo_cupon !== coupon.codigo_cupon);
    list.unshift({
      codigo_cupon: coupon.codigo_cupon,
      descripcion: coupon.descripcion || "Recompensa canjeada",
      telefono: telefono || global.PeyState?.state?.selectedPhone || null,
      canjeado: true,
      canjeado_en: new Date().toISOString(),
    });
    localStorage.setItem(LS_REDEEMED, JSON.stringify(list.slice(0, 50)));
  }

  async function apiFetch(path, options = {}) {
    const isPublic =
      path === "/health" ||
      path === "/api/auth/login" ||
      path === "/api/auth/token" ||
      path === "/api/auth/registro";
    let token = isPublic ? null : getToken();
    if (!isPublic && !token) {
      token = await ensureAuthenticated(false);
      if (!token) {
        const err = new Error("Inicia sesion para continuar.");
        err.status = 401;
        throw err;
      }
    }

    const headers = {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    };

    const res = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers,
    });

    if (res.status === 401 && !isPublic) {
      clearAuth();
      notifyAuthRequired();
    }

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      let msg = "";
      if (typeof data.detail === "string") msg = data.detail;
      else if (data.detail && data.detail.message) msg = data.detail.message;
      else if (Array.isArray(data.detail)) msg = data.detail.map((e) => e.msg || JSON.stringify(e)).join(", ");
      else msg = JSON.stringify(data.detail || data);
      const err = new Error(msg || `Error HTTP ${res.status}`);
      err.status = res.status;
      err.payload = data;
      throw err;
    }
    return data;
  }

  function normalizeClientesList(rawList, ordenesOverride) {
    const list = Array.isArray(rawList) ? rawList : [];
    const orders = Array.isArray(ordenesOverride)
      ? ordenesOverride
      : Array.isArray(global.PeyState?.state?.ordenes)
        ? global.PeyState.state.ordenes
        : [];

    const paidByPhone = new Map();
    for (const o of orders) {
      if (o.estado !== "PAID" && o.estado !== "REWARDED") continue;
      if (!o.cliente_telefono) continue;
      const arr = paidByPhone.get(o.cliente_telefono) || [];
      arr.push(o);
      paidByPhone.set(o.cliente_telefono, arr);
    }

    return list.map((c) => {
      const paid = paidByPhone.get(c.telefono) || [];
      const cuponesDisponibles =
        c.cupones_disponibles != null ? Number(c.cupones_disponibles) : Number(c.cupones_activos_count || 0);
      const totalCompras =
        c.total_compras != null
          ? Number(c.total_compras)
          : paid.length > 0
            ? paid.length
            : Number(c.visitas_acumuladas || 0);
      const paidSum = paid.reduce((acc, o) => acc + Number(o.monto_mxn || 0), 0);
      const importeAcumuladoReal =
        c.importe_acumulado_real != null
          ? Number(c.importe_acumulado_real)
          : paid.length > 0
            ? paidSum
            : Number(c.gasto_acumulado_mxn || 0);
      const ultimaActividad =
        c.ultima_actividad !== undefined
          ? c.ultima_actividad
          : paid[0]?.date_paid || paid[0]?.creado_en || null;
      const nivel = String(c.nivel_vip || "BRONCE").toUpperCase();
      const estadoCliente =
        c.estado_cliente ||
        (nivel === "ORO" || nivel === "PLATA"
          ? `VIP ${nivel}`
          : totalCompras >= 2
            ? "Recurrente"
            : totalCompras === 1
              ? "Activo"
              : "Nuevo");

      return {
        ...c,
        cupones_disponibles: cuponesDisponibles,
        total_compras: totalCompras,
        importe_acumulado_real: importeAcumuladoReal,
        ultima_actividad: ultimaActividad,
        estado_cliente: estadoCliente,
      };
    });
  }

  function normalizeClienteDetail(data) {
    if (!data || typeof data !== "object") return data;
    const hist = Array.isArray(data.historial_reciente) ? data.historial_reciente : [];
    const summary = (global.PeyState?.state?.clientes || []).find((x) => x.telefono === data.telefono) || null;
    const paidSum = hist.reduce((acc, h) => acc + Number(h.monto_mxn || 0), 0);

    const totalCompras =
      data.total_compras != null
        ? Number(data.total_compras)
        : Math.max(hist.length, Number(data.progreso?.visitas_acumuladas || 0));

    const importeAcumuladoReal =
      data.importe_acumulado_real != null
        ? Number(data.importe_acumulado_real)
        : Math.max(paidSum, Number(data.progreso?.gasto_acumulado_mxn || 0));

    const ultimaActividad =
      data.ultima_actividad !== undefined
        ? data.ultima_actividad
        : hist[0]?.date_paid || summary?.ultima_actividad || null;

    const creadoEn = data.creado_en !== undefined ? data.creado_en : summary?.creado_en || null;

    let frecuenciaDias = data.frecuencia_visitas_dias;
    if (frecuenciaDias === undefined) {
      const dated = hist.filter((h) => h.date_paid);
      if (dated.length >= 2) {
        const newest = new Date(dated[0].date_paid).getTime();
        const oldest = new Date(dated[dated.length - 1].date_paid).getTime();
        if (Number.isFinite(newest) && Number.isFinite(oldest)) {
          const spanDays = Math.abs(newest - oldest) / 86400000;
          frecuenciaDias = Math.max(1, Math.round(spanDays / (dated.length - 1)));
        } else {
          frecuenciaDias = null;
        }
      } else {
        frecuenciaDias = null;
      }
    }

    const nivel = String(data.progreso?.nivel_vip || "BRONCE").toUpperCase();
    const estadoCliente =
      data.estado_cliente ||
      summary?.estado_cliente ||
      (nivel === "ORO" || nivel === "PLATA"
        ? `VIP ${nivel}`
        : totalCompras >= 2
          ? "Recurrente"
          : totalCompras === 1
            ? "Activo"
            : "Nuevo");

    const activeCoupons = Array.isArray(data.cupones_activos) ? data.cupones_activos : [];
    const activeCodes = new Set(activeCoupons.map((c) => c.codigo_cupon));
    const redeemedExtras = readRedeemedCache().filter(
      (c) => !activeCodes.has(c.codigo_cupon) && (!c.telefono || c.telefono === data.telefono)
    );
    const cuponesHistorial = Array.isArray(data.cupones_historial)
      ? data.cupones_historial
      : [...activeCoupons, ...redeemedExtras];

    return {
      ...data,
      creado_en: creadoEn,
      total_compras: totalCompras,
      importe_acumulado_real: importeAcumuladoReal,
      frecuencia_visitas_dias: frecuenciaDias,
      ultima_actividad: ultimaActividad,
      estado_cliente: estadoCliente,
      cupones_activos: activeCoupons,
      cupones_historial: cuponesHistorial,
      historial_reciente: hist,
    };
  }

  function synthesizeAuditLogs({ tipo = "ALL", estado = "ALL", q = "", limit = 100 } = {}, ordersInput, configInput) {
    const orders = Array.isArray(ordersInput)
      ? ordersInput
      : Array.isArray(global.PeyState?.state?.ordenes)
        ? global.PeyState.state.ordenes
        : [];
    const cfg = configInput || global.PeyState?.state?.config || null;
    const rows = [];
    let seq = 1;

    if (cfg) {
      rows.push({
        id: seq++,
        tipo: "CONFIGURACION",
        accion: "REGLA_LEALTAD_ACTIVA",
        referencia: cfg.modo_lealtad || "VISITS",
        estado: cfg.activo ? "OK" : "WARN",
        detalle: `Comercio ${cfg.nombre_negocio || "PeyPoints"} en modalidad ${cfg.modo_lealtad || "VISITS"} (${cfg.activo ? "activa" : "pausada"}).`,
        metadata_json: {
          modo_lealtad: cfg.modo_lealtad,
          activo: cfg.activo,
          periodo_bloqueo_dias: cfg.periodo_bloqueo_dias ?? 30,
          bloqueado_hasta: cfg.bloqueado_hasta || null,
        },
        creado_en: cfg.ultimo_cambio_programa_en || new Date().toISOString(),
      });
    }

    for (const o of orders) {
      const st = String(o.estado || "PENDING").toUpperCase();
      const rowTipo =
        st === "REWARDED"
          ? "RECOMPENSA"
          : st === "FAILED" || st === "REJECTED"
            ? "ERROR"
            : "OPERACION";
      const rowEstado =
        st === "FAILED" || st === "REJECTED"
          ? "ERROR"
          : st === "EXPIRED" || o.doble_cobro_detectado
            ? "WARN"
            : "OK";
      const accion =
        st === "REWARDED"
          ? "PAGO_Y_LEALTAD_APLICADA"
          : st === "PAID"
            ? "PAGO_CODI_CONFIRMADO"
            : st === "EXPIRED"
              ? "ORDEN_EXPIRADA"
              : st === "FAILED" || st === "REJECTED"
                ? "COBRO_NO_COMPLETADO"
                : "COBRO_CODI_EMITIDO";

      rows.push({
        id: seq++,
        tipo: rowTipo,
        accion,
        referencia: o.num_ref,
        estado: rowEstado,
        detalle: `Cobro CoDi ${o.canal || "PN"} por $${Number(o.monto_mxn || 0).toFixed(2)} MXN a ${o.cliente_nombre || "Cliente"} (${st}).`,
        metadata_json: {
          canal: o.canal,
          monto_mxn: o.monto_mxn,
          estado: st,
          pey_transaction_id: o.pey_transaction_id || null,
          doble_cobro_detectado: Boolean(o.doble_cobro_detectado),
        },
        creado_en: o.date_paid || o.creado_en,
      });
    }

    const tipoF = String(tipo || "ALL").trim().toUpperCase();
    const estadoF = String(estado || "ALL").trim().toUpperCase();
    const query = String(q || "").trim().toLowerCase();

    return rows
      .filter((ev) => {
        if (tipoF !== "ALL" && ev.tipo !== tipoF) return false;
        if (estadoF !== "ALL" && ev.estado !== estadoF) return false;
        if (query) {
          const hay = `${ev.accion} ${ev.referencia || ""} ${ev.detalle}`.toLowerCase();
          if (!hay.includes(query)) return false;
        }
        return true;
      })
      .slice(0, Math.max(1, Number(limit || 100)));
  }

  function connectWebSocket({ onStatus, onMessage }) {
    const seq = ++wsSeq;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (ws) {
      manualClose = true;
      try {
        ws.close();
      } catch (_) {}
      manualClose = false;
      ws = null;
    }

    const wsProto = baseUrl.startsWith("https://") ? "wss://" : "ws://";
    const hostPart = baseUrl.replace(/^https?:\/\//, "").replace(/\/+$/, "");
    const displayUrl = `${wsProto}${hostPart}/ws/tablero`;
    onStatus("connecting", displayUrl);

    ensureAuthenticated(false).then((token) => {
      if (seq !== wsSeq) return;
      const wsUrl = token ? `${displayUrl}?token=${encodeURIComponent(token)}` : displayUrl;
      const sock = new WebSocket(wsUrl);
      ws = sock;

      sock.onopen = () => {
        if (seq !== wsSeq) return;
        onStatus("connected", displayUrl);
      };

      sock.onmessage = (ev) => {
        if (seq !== wsSeq) return;
        try {
          const parsed = JSON.parse(ev.data);
          onMessage(parsed, ev.data);
        } catch (_) {
          onMessage({ evento: "RAW", data: ev.data }, ev.data);
        }
      };

      sock.onclose = () => {
        if (seq !== wsSeq) return;
        onStatus("disconnected", displayUrl);
        if (!manualClose) {
          reconnectTimer = setTimeout(() => {
            connectWebSocket({ onStatus, onMessage });
          }, 4500);
        }
      };

      sock.onerror = () => {
        if (seq !== wsSeq) return;
        onStatus("error", displayUrl);
      };
    });
  }

  function sendPing() {
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send("ping");
    return true;
  }

  global.PeyAPI = {
    getBaseUrl,
    setBaseUrl,
    resetBaseUrl,
    login,
    logout,
    isAuthenticated: () => Boolean(getToken()),
    getToken,
    getAuthUser,
    ensureAuthenticated,
    normalizeClientesList,
    apiFetch,
    connectWebSocket,
    sendPing,
    // Endpoints (aligned with FastAPI v2.0 backend)
    health: () => apiFetch("/health"),
    getProductos: () => apiFetch("/api/productos"),
    createProducto: (payload) =>
      apiFetch("/api/productos", { method: "POST", body: JSON.stringify(payload) }),
    deleteProducto: (codigo) =>
      apiFetch(`/api/productos/${encodeURIComponent(codigo)}`, { method: "DELETE" }),
    getUsuarios: () => apiFetch("/api/auth/usuarios"),
    createUsuario: (payload) =>
      apiFetch("/api/auth/usuarios", { method: "POST", body: JSON.stringify(payload) }),
    getEmpresasAfiliadas: (soloActivas = true) =>
      apiFetch(`/api/crm/empresas-afiliadas?solo_activas=${soloActivas ? "true" : "false"}`),
    createEmpresaAfiliada: (payload) =>
      apiFetch("/api/crm/empresas-afiliadas", { method: "POST", body: JSON.stringify(payload) }),
    createRecompensaAfiliada: (payload) =>
      apiFetch("/api/crm/recompensas-afiliadas", { method: "POST", body: JSON.stringify(payload) }),
    emitirRecompensaAfiliada: (recompensaId, telefono) =>
      apiFetch(`/api/crm/recompensas-afiliadas/${encodeURIComponent(recompensaId)}/emitir`, {
        method: "POST",
        body: JSON.stringify({ telefono }),
      }),
    getOrdenes: (limit = 100) => apiFetch(`/api/ordenes?limit=${limit}`),
    getOrden: (numRef) => apiFetch(`/api/ordenes/${encodeURIComponent(numRef)}`),
    cobrar: (payload) => {
      const cleanPayload = {
        ...payload,
        confirmado: payload?.confirmado === true,
        concepto: sanitizeSafeText(payload?.concepto, 40, 10),
        nombre_cliente: payload?.nombre_cliente
          ? sanitizeSafeText(payload.nombre_cliente, 100)
          : null,
      };
      return apiFetch("/api/ordenes/cobrar", {
        method: "POST",
        body: JSON.stringify(cleanPayload),
      });
    },
    expirarOrden: (numRef) =>
      apiFetch(`/api/ordenes/${encodeURIComponent(numRef)}/expirar`, { method: "POST" }),
    reenviarOrden: (numRef) =>
      apiFetch(`/api/ordenes/${encodeURIComponent(numRef)}/reenviar`, { method: "POST" }),
    getClientes: async (q = "", nivel = "ALL") => {
      const raw = await apiFetch(`/api/clientes?q=${encodeURIComponent(q)}`);
      let normalized = normalizeClientesList(raw);
      const nivelFilter = String(nivel || "ALL").trim().toUpperCase();
      if (nivelFilter !== "ALL") {
        normalized = normalized.filter((c) => String(c.nivel_vip || "").toUpperCase() === nivelFilter);
      }
      return normalized;
    },
    getCliente: async (telefono) => {
      const data = await apiFetch(`/api/clientes/${encodeURIComponent(telefono)}`);
      return normalizeClienteDetail(data);
    },
    getNegocioConfig: () => apiFetch("/api/negocio/config"),
    updateNegocioConfig: (payload) => {
      const cleanPayload = {
        ...payload,
        periodo_bloqueo_dias: payload?.periodo_bloqueo_dias ?? 30,
        regla_json: sanitizeReglaJson(payload?.regla_json),
      };
      return apiFetch("/api/negocio/config", {
        method: "PUT",
        body: JSON.stringify(cleanPayload),
      });
    },
    canjearCupon: async (codigo) => {
      const res = await apiFetch(`/api/recompensas/${encodeURIComponent(codigo)}/canjear`, {
        method: "POST",
      });
      recordRedeemedCoupon(res);
      return res;
    },
    getAuditoria: async ({ tipo = "ALL", estado = "ALL", q = "", limit = 100 } = {}) => {
      try {
        return await apiFetch(
          `/api/auditoria?tipo=${encodeURIComponent(tipo)}&estado=${encodeURIComponent(estado)}&q=${encodeURIComponent(q)}&limit=${limit}`
        );
      } catch (err) {
        if (err && err.status === 404) {
          let orders = global.PeyState?.state?.ordenes;
          if (!Array.isArray(orders) || !orders.length) {
            orders = await apiFetch("/api/ordenes?limit=100").catch(() => []);
          }
          return synthesizeAuditLogs({ tipo, estado, q, limit }, orders, global.PeyState?.state?.config);
        }
        throw err;
      }
    },
    simularPago: (numRef) =>
      apiFetch(`/api/dev/simular-pago/${encodeURIComponent(numRef)}`, { method: "POST" }),
  };
})(window);
