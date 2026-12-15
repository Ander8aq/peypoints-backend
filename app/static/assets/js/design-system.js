/* ==========================================================================
   PeyPoints 2.0 — Design System Helpers, Formatters, Modals & Toasts
   ========================================================================== */

(function (global) {
  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMXN(value, decimals = 2) {
    const num = Number(value || 0);
    return `$${num.toLocaleString("es-MX", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })}`;
  }

  function formatDateTime(isoStr) {
    if (!isoStr) return "—";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return String(isoStr);
    const now = new Date();
    const isToday =
      d.getDate() === now.getDate() &&
      d.getMonth() === now.getMonth() &&
      d.getFullYear() === now.getFullYear();
    const time = d.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
    if (isToday) return `Hoy, ${time}`;
    return `${d.toLocaleDateString("es-MX", { day: "numeric", month: "short" })}, ${time}`;
  }

  function normalizePhone(raw) {
    let digits = String(raw || "").replace(/\D/g, "");
    if (digits.length === 12 && digits.startsWith("52")) digits = digits.slice(2);
    else if (digits.length === 13 && digits.startsWith("521")) digits = digits.slice(3);
    return digits;
  }

  // Exact backend formula from app/loyalty_engine.py: 3.5% + IVA (16%) = 4.06%
  function calcTpvSavings(amountMxn) {
    return Number((Number(amountMxn || 0) * 0.035 * 1.16).toFixed(2));
  }

  function statusBadge(estado) {
    const st = String(estado || "").toUpperCase();
    if (st === "PAID" || st === "REWARDED") {
      const label = st === "REWARDED" ? "Aprobada · Lealtad" : "Aprobada";
      return `<span class="badge badge-mint"><span class="badge-dot"></span>${label}</span>`;
    }
    if (st === "PENDING") {
      return `<span class="badge badge-amber"><span class="badge-dot"></span>Pendiente</span>`;
    }
    if (st === "EXPIRED") {
      return `<span class="badge badge-neutral"><span class="badge-dot"></span>Expirada</span>`;
    }
    if (st === "REJECTED") {
      return `<span class="badge badge-danger"><span class="badge-dot"></span>Rechazada</span>`;
    }
    if (st === "FAILED") {
      return `<span class="badge badge-danger"><span class="badge-dot"></span>Fallida</span>`;
    }
    return `<span class="badge badge-neutral">${escapeHtml(st)}</span>`;
  }

  function vipBadge(nivel) {
    const n = String(nivel || "BRONCE").toUpperCase();
    if (n === "ORO") return `<span class="badge badge-amber">${PeyIcons.icon("crown", 13)} ORO</span>`;
    if (n === "PLATA") return `<span class="badge badge-lavender">${PeyIcons.icon("sparkles", 13)} PLATA</span>`;
    return `<span class="badge badge-neutral">BRONCE</span>`;
  }

  function modeLabel(mode) {
    const map = {
      VISITS: "Sellos por visita",
      POINTS: "Puntos por compra",
      SPEND_GOAL: "Meta de gasto",
      MEMBERSHIP: "Niveles VIP",
    };
    return map[mode] || mode;
  }

  function miamiPalmsSvg(color = "#18122B") {
    return `<svg viewBox="0 0 260 190" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M162 190V116h28v74h-28Z" fill="${color}" fill-opacity="0.22"/>
      <path d="M196 190V98h32v92h-32Z" fill="${color}" fill-opacity="0.28"/>
      <path d="M168 116l10-14h12l-10 14h-12Z" fill="${color}" fill-opacity="0.18"/>
      <path d="M98 190c4-46 14-82 28-112" stroke="${color}" stroke-opacity="0.45" stroke-width="5" stroke-linecap="round"/>
      <path d="M126 78c-18-12-38-10-52 4 14-3 32-1 45 6-20 4-35 16-41 32 14-12 31-18 48-18-8 14-9 30-2 45 2-15 10-29 22-38 8 11 19 20 33 24-8-14-14-27-26-36 16-2 32 2 44 12-10-15-26-24-44-25 14-10 29-14 45-12-17-9-38-8-55 2-6-16-20-26-38-28 15 6 26 16 32 28-6-1-12-2-19-2Z" fill="${color}" fill-opacity="0.42"/>
      <path d="M214 190c2-32 8-58 18-80" stroke="${color}" stroke-opacity="0.42" stroke-width="4" stroke-linecap="round"/>
      <path d="M232 110c-14-9-30-7-41 4 12-2 25 0 36 5-16 3-28 13-33 25 11-10 25-14 38-14-6 11-7 23-1 35 1-12 8-22 17-29 6 8 15 15 26 18-6-11-11-21-20-28 13-2 25 2 35 9-8-12-21-19-35-19 11-8 23-11 35-9-13-7-30-6-43 2-5-12-16-20-30-22 12 5 20 12 25 22-5 0-9-1-14-1Z" fill="${color}" fill-opacity="0.4"/>
    </svg>`;
  }

  function geoWavesSvg(idSuffix = "hero") {
    return `<svg viewBox="0 0 600 260" fill="none" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="gw-${idSuffix}" x1="0" y1="0" x2="600" y2="260" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#FF5B91" stop-opacity="0.55"/>
          <stop offset="50%" stop-color="#FFBE3B" stop-opacity="0.45"/>
          <stop offset="100%" stop-color="#8A4FFF" stop-opacity="0.45"/>
        </linearGradient>
      </defs>
      <path d="M-20 190 C 120 120, 210 230, 350 155 C 460 95, 535 140, 620 75" stroke="url(#gw-${idSuffix})" stroke-width="1.5"/>
      <path d="M-20 218 C 130 152, 230 250, 375 178 C 480 126, 550 165, 620 105" stroke="url(#gw-${idSuffix})" stroke-width="1.25" stroke-opacity="0.72"/>
      <path d="M-20 246 C 145 184, 248 268, 398 202 C 500 156, 565 190, 620 136" stroke="url(#gw-${idSuffix})" stroke-width="1" stroke-opacity="0.5"/>
      <circle cx="515" cy="48" r="95" stroke="url(#gw-${idSuffix})" stroke-opacity="0.22" stroke-width="1"/>
      <circle cx="515" cy="48" r="56" stroke="url(#gw-${idSuffix})" stroke-opacity="0.16" stroke-width="1"/>
    </svg>`;
  }

  function holoOrbSvg(variant = "orb", idSuffix = "1") {
    if (variant === "disc") {
      return `<svg viewBox="0 0 64 64" width="54" height="54" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
        <defs>
          <linearGradient id="hd-${idSuffix}" x1="10" y1="8" x2="54" y2="56" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="#C4A5FF"/>
            <stop offset="42%" stop-color="#8A4FFF"/>
            <stop offset="78%" stop-color="#FF5B91"/>
            <stop offset="100%" stop-color="#FFBE3B"/>
          </linearGradient>
        </defs>
        <ellipse cx="32" cy="36" rx="20" ry="11" fill="url(#hd-${idSuffix})" fill-opacity="0.45"/>
        <ellipse cx="32" cy="30" rx="20" ry="11" fill="url(#hd-${idSuffix})" stroke="#FAF7F2" stroke-opacity="0.65" stroke-width="1.4"/>
        <ellipse cx="32" cy="24" rx="14" ry="7.5" fill="#0F0B1A" fill-opacity="0.48" stroke="#C4A5FF" stroke-opacity="0.7" stroke-width="1"/>
      </svg>`;
    }
    return `<svg viewBox="0 0 64 64" width="54" height="54" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <defs>
        <radialGradient id="ho-${idSuffix}" cx="35%" cy="28%" r="72%">
          <stop offset="0%" stop-color="#FAF7F2"/>
          <stop offset="28%" stop-color="#FFBE3B"/>
          <stop offset="65%" stop-color="#FF5B91"/>
          <stop offset="88%" stop-color="#8A4FFF"/>
          <stop offset="100%" stop-color="#FF5B91"/>
        </radialGradient>
      </defs>
      <circle cx="32" cy="32" r="22" fill="url(#ho-${idSuffix})" stroke="rgba(250, 247, 242,0.55)" stroke-width="1.2"/>
      <ellipse cx="25" cy="22" rx="7" ry="4" transform="rotate(-24 25 22)" fill="#FFFFFF" fill-opacity="0.55"/>
    </svg>`;
  }

  function animateCounters(root) {
    if (!root) return;
    const els = root.querySelectorAll("[data-count-to]");
    if (!els.length) return;
    const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    els.forEach((el) => {
      const target = Number(el.dataset.countTo || 0);
      const decimals = Number(el.dataset.countDecimals || 0);
      const prefix = el.dataset.countPrefix || "";
      const suffix = el.dataset.countSuffix || "";
      const format = (v) =>
        `${prefix}${v.toLocaleString("es-MX", {
          minimumFractionDigits: decimals,
          maximumFractionDigits: decimals,
        })}${suffix}`;
      if (reduce || !Number.isFinite(target) || target === 0) {
        el.textContent = format(target);
        return;
      }
      const duration = 260;
      const start = performance.now();
      const tick = (now) => {
        const t = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - t, 3);
        el.textContent = format(target * eased);
        if (t < 1) requestAnimationFrame(tick);
        else el.textContent = format(target);
      };
      requestAnimationFrame(tick);
    });
  }

  function showToast({ title, message = "", type = "info", duration = 4200 }) {
    const stack = document.getElementById("toastStack");
    if (!stack) return;
    const iconName =
      type === "success" ? "check-circle" : type === "error" ? "alert" : type === "warn" ? "clock" : "zap";
    const el = document.createElement("div");
    el.className = `toast toast--${type}`;
    el.innerHTML = `
      <span style="color:${type === "success" ? "#35C99A" : type === "error" ? "#FF8FA3" : type === "warn" ? "#FFB52E" : "#13B8A6"};margin-top:2px;">
        ${PeyIcons.icon(iconName, 18)}
      </span>
      <div style="flex:1;min-width:0;">
        <div style="font-weight:600;font-size:13px;">${escapeHtml(title)}</div>
        ${message ? `<div style="font-size:12px;color:rgba(255,255,255,0.75);margin-top:2px;">${escapeHtml(message)}</div>` : ""}
      </div>
      <button type="button" aria-label="Cerrar notificación" style="background:none;border:none;color:rgba(255,255,255,0.6);cursor:pointer;padding:2px;">
        ${PeyIcons.icon("x", 15)}
      </button>
    `;
    const close = () => el.remove();
    el.querySelector("button").addEventListener("click", close);
    stack.appendChild(el);
    if (duration > 0) setTimeout(close, duration);
  }

  function openModal({ title, bodyHtml, footerHtml = "" }) {
    const root = document.getElementById("modalRoot");
    if (!root) return;
    root.innerHTML = `
      <div class="modal-backdrop is-open" role="dialog" aria-modal="true" aria-label="${escapeHtml(title)}">
        <div class="modal-panel">
          <div class="modal-head">
            <h3 style="font-size:17px;font-weight:700;color:#18122B;">${escapeHtml(title)}</h3>
            <button type="button" class="btn btn-tertiary btn-sm" id="modalCloseBtn" aria-label="Cerrar">${PeyIcons.icon("x", 16)}</button>
          </div>
          <div class="modal-body">${bodyHtml}</div>
          ${footerHtml ? `<div class="modal-foot">${footerHtml}</div>` : ""}
        </div>
      </div>
    `;
    const backdrop = root.querySelector(".modal-backdrop");
    const close = () => {
      backdrop.classList.remove("is-open");
      setTimeout(() => (root.innerHTML = ""), 180);
    };
    root.querySelector("#modalCloseBtn").addEventListener("click", close);
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) close();
    });
    return { close, root };
  }

  function confirmDialog({ title, message, confirmLabel = "Confirmar", confirmClass = "btn-primary" }) {
    return new Promise((resolve) => {
      const modal = openModal({
        title,
        bodyHtml: `<p style="font-size:14px;color:#D6CEE8;line-height:1.5;">${escapeHtml(message)}</p>`,
        footerHtml: `
          <button type="button" class="btn btn-secondary" id="confirmCancel">Cancelar</button>
          <button type="button" class="btn ${confirmClass}" id="confirmOk">${escapeHtml(confirmLabel)}</button>
        `,
      });
      modal.root.querySelector("#confirmCancel").addEventListener("click", () => {
        modal.close();
        resolve(false);
      });
      modal.root.querySelector("#confirmOk").addEventListener("click", () => {
        modal.close();
        resolve(true);
      });
    });
  }

  function emptyState({ icon = "sparkles", title, desc, actionHtml = "" }) {
    return `
      <div class="empty-state">
        <div class="empty-state-icon">${PeyIcons.icon(icon, 22)}</div>
        <div class="empty-state-title">${escapeHtml(title)}</div>
        <div class="empty-state-desc">${escapeHtml(desc)}</div>
        ${actionHtml}
      </div>
    `;
  }

  function skeletonCards(count = 4) {
    return Array.from({ length: count })
      .map(
        () => `<div class="card"><div class="skeleton" style="height:14px;width:45%;"></div><div class="skeleton" style="height:30px;width:65%;margin-top:10px;"></div><div class="skeleton" style="height:36px;width:100%;margin-top:14px;"></div></div>`
      )
      .join("");
  }

  async function copyText(text, label = "Copiado") {
    try {
      await navigator.clipboard.writeText(text);
      showToast({ title: label, message: text, type: "success", duration: 2400 });
    } catch (_) {
      showToast({ title: "No se pudo copiar automáticamente", message: text, type: "warn" });
    }
  }

  function openReceiptModal(order, merchantName = "Comercio") {
    if (!order) return;
    const isApproved = order.estado === "PAID" || order.estado === "REWARDED";
    const ahorro = order.ahorro_comision_mxn ?? calcTpvSavings(order.monto_mxn);
    const receiptText = [
      `Comprobante CoDi · ${merchantName}`,
      `Referencia: ${order.num_ref}`,
      `TX Pey: ${order.pey_transaction_id || "—"}`,
      `Cliente: ${order.cliente_nombre || "Cliente"} (${order.cliente_telefono || "—"})`,
      `Concepto: ${order.concepto || "Cobro CoDi"}`,
      `Importe: ${formatMXN(order.monto_mxn)} MXN (Comisión CoDi $0.00)`,
      `Estado: ${order.estado}`,
      order.beneficio_otorgado ? `Lealtad: ${order.beneficio_otorgado}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    const modal = openModal({
      title: isApproved ? "Comprobante digital CoDi" : `Resumen de cobro · ${order.num_ref}`,
      bodyHtml: `
        <div class="receipt-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:14px;">
            <div>
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.08em;color:var(--turquoise);font-weight:700;">${escapeHtml(merchantName)}</div>
              <div class="tabular-nums" style="font-size:1.85rem;font-weight:800;color:#FAF7F2;line-height:1.1;margin-top:3px;">${formatMXN(order.monto_mxn)} <span style="font-size:12px;color:var(--text-muted);">MXN</span></div>
            </div>
            ${statusBadge(order.estado)}
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;font-size:13px;border-top:1px dashed rgba(255, 220, 168,0.22);padding-top:12px;">
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">Referencia</span><strong class="mono" style="color:#FAF7F2;">${escapeHtml(order.num_ref)}</strong></div>
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">ID Pey CoDi</span><span class="mono" style="color:var(--text-secondary);font-size:12px;">${escapeHtml(order.pey_transaction_id || "—")}</span></div>
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">Cliente</span><strong style="color:#FAF7F2;">${escapeHtml(order.cliente_nombre || "—")} · ${escapeHtml(order.cliente_telefono || "—")}</strong></div>
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">Concepto</span><span>${escapeHtml(order.concepto || "Cobro CoDi mostrador")}</span></div>
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">Canal / Comisión</span><span style="color:var(--mint);font-weight:600;">CoDi ${escapeHtml(order.canal)} · $0.00 MXN</span></div>
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">Ahorro vs TPV (4.06%)</span><strong class="tabular-nums" style="color:var(--turquoise);">${formatMXN(ahorro)} MXN</strong></div>
            <div style="display:flex;justify-content:space-between;gap:10px;"><span style="color:var(--text-muted);">Fecha pago</span><span>${formatDateTime(order.date_paid || order.creado_en)}</span></div>
          </div>
          ${
            order.beneficio_otorgado
              ? `<div class="alert-banner alert-banner--info" style="margin-top:14px;">
                  ${PeyIcons.icon("gift", 16)}
                  <div><strong>Beneficio acreditado</strong><div>${escapeHtml(order.beneficio_otorgado)}</div></div>
                </div>`
              : ""
          }
        </div>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" id="receiptCopyBtn">${PeyIcons.icon("copy", 14)} Copiar folio</button>
        <button type="button" class="btn btn-primary" id="receiptCloseBtn">Cerrar</button>
      `,
    });
    modal?.root.querySelector("#receiptCopyBtn")?.addEventListener("click", () => {
      copyText(receiptText, "Comprobante copiado");
    });
    modal?.root.querySelector("#receiptCloseBtn")?.addEventListener("click", () => modal.close());
  }

  function openOrderDetailModal(order, merchantName = "Comercio", { onViewClient } = {}) {
    if (!order) return;
    const modal = openModal({
      title: `Detalle operativo · ${order.num_ref}`,
      bodyHtml: `
        <div style="display:flex;flex-direction:column;gap:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;">
            <div>
              <div style="font-size:12px;color:var(--text-muted);">${escapeHtml(order.cliente_nombre)} · <span class="mono">${escapeHtml(order.cliente_telefono)}</span></div>
              <div class="tabular-nums" style="font-size:1.6rem;font-weight:800;color:#FAF7F2;">${formatMXN(order.monto_mxn)} <span style="font-size:12px;color:var(--text-muted);">MXN</span></div>
            </div>
            ${statusBadge(order.estado)}
          </div>
          <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);border-radius:14px;padding:12px 14px;display:flex;flex-direction:column;gap:7px;font-size:12.5px;">
            <div style="display:flex;justify-content:space-between;gap:8px;"><span style="color:var(--text-muted);">TX ID</span><span class="mono">${escapeHtml(order.pey_transaction_id || "—")}</span></div>
            <div style="display:flex;justify-content:space-between;gap:8px;"><span style="color:var(--text-muted);">Concepto</span><span>${escapeHtml(order.concepto || "—")}</span></div>
            <div style="display:flex;justify-content:space-between;gap:8px;"><span style="color:var(--text-muted);">Creada</span><span>${formatDateTime(order.creado_en)}</span></div>
            <div style="display:flex;justify-content:space-between;gap:8px;"><span style="color:var(--text-muted);">Expira</span><span>${order.expira_en ? formatDateTime(order.expira_en) : "Estándar CoDi"}</span></div>
            <div style="display:flex;justify-content:space-between;gap:8px;"><span style="color:var(--text-muted);">Confirmada</span><span>${order.date_paid ? formatDateTime(order.date_paid) : "Pendiente"}</span></div>
            <div style="display:flex;justify-content:space-between;gap:8px;"><span style="color:var(--text-muted);">WebSocket emitido</span><span>${order.notification_sent ? "Sí (tiempo real)" : "No / Polling"}</span></div>
          </div>
          ${
            order.beneficio_otorgado
              ? `<div style="padding:10px 12px;border-radius:12px;background:var(--turquoise-soft);border:1px solid rgba(255, 190, 59,0.3);font-size:12.5px;color:#FAF7F2;">
                  <strong style="color:var(--turquoise);">Lealtad:</strong> ${escapeHtml(order.beneficio_otorgado)}
                </div>`
              : ""
          }
          ${
            order.webhook_resumen
              ? `<div>
                  <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text-muted);margin-bottom:6px;">Payload de confirmación (sanitizado)</div>
                  <pre class="ws-event-json" style="margin:0;max-height:150px;">${escapeHtml(JSON.stringify(order.webhook_resumen, null, 2))}</pre>
                </div>`
              : ""
          }
        </div>
      `,
      footerHtml: `
        ${
          order.estado === "PAID" || order.estado === "REWARDED"
            ? `<button type="button" class="btn btn-turquoise btn-sm" id="detailReceiptBtn">${PeyIcons.icon("file-text", 14)} Ver comprobante</button>`
            : ""
        }
        ${
          order.cliente_telefono
            ? `<button type="button" class="btn btn-secondary btn-sm" id="detailClientBtn">${PeyIcons.icon("users", 14)} Perfil cliente</button>`
            : ""
        }
        <button type="button" class="btn btn-primary btn-sm" id="detailCloseBtn">Cerrar</button>
      `,
    });
    modal?.root.querySelector("#detailReceiptBtn")?.addEventListener("click", () => {
      modal.close();
      setTimeout(() => openReceiptModal(order, merchantName), 190);
    });
    modal?.root.querySelector("#detailClientBtn")?.addEventListener("click", () => {
      modal.close();
      if (onViewClient) onViewClient(order.cliente_telefono);
    });
    modal?.root.querySelector("#detailCloseBtn")?.addEventListener("click", () => modal.close());
  }

  global.PeyUI = {
    escapeHtml,
    formatMXN,
    formatDateTime,
    normalizePhone,
    calcTpvSavings,
    statusBadge,
    vipBadge,
    modeLabel,
    miamiPalmsSvg,
    geoWavesSvg,
    holoOrbSvg,
    animateCounters,
    showToast,
    openModal,
    openReceiptModal,
    openOrderDetailModal,
    confirmDialog,
    emptyState,
    skeletonCards,
    copyText,
  };
})(window);
