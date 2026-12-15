/* ==========================================================================
   PeyPoints 3.0 — Módulo 1: Cobrar (POS Keypad, QR CoDi, Expiración y Comprobante)
   ========================================================================== */

(function (global) {
  let numpadBuffer = null;
  let countdownInterval = null;

  function clearCountdown() {
    if (countdownInterval) {
      clearInterval(countdownInterval);
      countdownInterval = null;
    }
  }

  function formatRemaining(isoStr) {
    if (!isoStr) return "";
    const target = new Date(isoStr).getTime();
    if (Number.isNaN(target)) return "";
    const diffSec = Math.max(0, Math.floor((target - Date.now()) / 1000));
    const m = Math.floor(diffSec / 60);
    const s = diffSec % 60;
    return diffSec === 0 ? "Tiempo vencido" : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function renderFlowStepper(activeOrder) {
    const st = activeOrder?.estado || null;
    const hasReward = st === "REWARDED";
    const isPaid = st === "PAID" || st === "REWARDED";
    const isPending = st === "PENDING";
    const isExpired = st === "EXPIRED" || st === "REJECTED" || st === "FAILED";

    const steps = [
      {
        title: "Cobro enviado",
        desc: activeOrder
          ? `Referencia ${activeOrder.num_ref} registrada en el servidor.`
          : "Al emitir el cobro se crea la orden y se conecta con Pey / CoDi.",
        state: activeOrder ? "is-done" : "",
      },
      {
        title: "Esperando aprobación bancaria",
        desc: isPending
          ? activeOrder.canal === "QR"
            ? "El cliente debe escanear el código QR CoDi desde su app bancaria."
            : "Notificación Push CoDi enviada al celular del cliente."
          : st === "REJECTED"
            ? "La solicitud fue rechazada por el banco o usuario."
            : st === "FAILED"
              ? "Fallo al despachar la solicitud ante Pey; puedes reenviar el cobro."
              : st === "EXPIRED"
              ? "La solicitud expiró antes de confirmarse el pago."
              : isPaid
                ? "Autorización bancaria CoDi completada."
                : "El cliente recibe el QR o notificación push en su banco.",
        state: isPending ? "is-active" : isPaid ? "is-done" : isExpired ? "is-error" : "",
      },
      {
        title: "Pago confirmado por el servidor",
        desc: isPaid
          ? "Webhook verificado con Standard Webhooks HMAC-SHA256."
          : "Esperando confirmación criptográfica en /webhooks/pey.",
        state: isPaid ? "is-done" : "",
      },
      {
        title: "Beneficio aplicado al cliente",
        desc: hasReward
          ? activeOrder.beneficio_otorgado || "Puntos, sello o nivel VIP acreditado automáticamente."
          : "El motor de lealtad procesará la recompensa al confirmar el pago.",
        state: hasReward ? "is-done" : "",
      },
    ];

    return `
      <div class="flow-stepper">
        ${steps
          .map(
            (s, idx) => `
          <div class="flow-step ${s.state}">
            <div class="flow-step-marker">
              ${
                s.state === "is-done"
                  ? PeyIcons.icon("check", 15)
                  : s.state === "is-error"
                    ? PeyIcons.icon("x", 15)
                    : idx + 1
              }
            </div>
            <div>
              <div class="flow-step-title">${s.title}</div>
              <div class="flow-step-desc">${PeyUI.escapeHtml(s.desc)}</div>
            </div>
          </div>`
          )
          .join("")}
      </div>
    `;
  }

  function renderCharge(container, state) {
    clearCountdown();
    const productos = state.productos || [];
    const savings = PeyUI.calcTpvSavings(state.chargeMonto);
    const knownClients = PeyState.getKnownClients();
    const active = state.activeOrder;
    const merchantName = state.config?.nombre_negocio || "Sin Culpa Coffee & Bakery";
    const recentCharges = (state.ordenes || []).slice(0, 5);

    container.innerHTML = `
      <div class="view-header">
        <div>
          <h2 class="view-title">Nuevo cobro</h2>
          <p class="view-desc">Captura rápida con teclado visual, QR CoDi dinámico, comprobante digital e historial inmediato.</p>
        </div>
        <div class="client-chip-list">
          ${knownClients
            .slice(0, 4)
            .map(
              (c) => `
            <button type="button" class="client-chip ${state.chargeTelefono === c.telefono ? "is-active" : ""}" data-quick-client="${PeyUI.escapeHtml(c.telefono)}" data-quick-name="${PeyUI.escapeHtml(c.nombre)}">
              ${PeyIcons.icon("users", 13)} ${PeyUI.escapeHtml(c.nombre.split(" ")[0])} (${c.telefono.slice(-4)})
            </button>`
            )
            .join("")}
        </div>
      </div>

      <div class="grid grid-12" style="margin-bottom:20px;">
        <!-- Left: POS Capture Panel -->
        <section class="card card--elevated span-7">
          <!-- Protagonist Amount & Visual Keypad -->
          <div class="pos-capture-split">
            <div class="pos-amount-stage">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                <span style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.09em;color:var(--turquoise);">Importe a cobrar</span>
                <span class="badge badge-mint">$0.00 comisión</span>
              </div>
              <div>
                <div class="pos-amount-hero tabular-nums" id="posAmountDisplay">${PeyUI.formatMXN(state.chargeMonto)} <span style="font-size:13px;font-weight:600;color:var(--text-muted);">MXN</span></div>
                <div style="margin-top:8px;" class="input-prefix-wrap">
                  <span class="input-prefix">$</span>
                  <input id="chargeMontoInput" class="input tabular-nums" type="number" step="0.01" min="0.01" max="100000" value="${Number(state.chargeMonto || 0).toFixed(2)}" aria-label="Importe numérico" />
                </div>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <button type="button" class="btn btn-secondary btn-sm" data-quick-add="20">+$20</button>
                <button type="button" class="btn btn-secondary btn-sm" data-quick-add="50">+$50</button>
                <button type="button" class="btn btn-secondary btn-sm" data-quick-add="100">+$100</button>
                <button type="button" class="btn btn-tertiary btn-sm" data-quick-clear>Limpiar</button>
              </div>
            </div>

            <div class="numpad-grid" role="group" aria-label="Teclado numérico de cobro">
              ${["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0"]
                .map(
                  (k) => `<button type="button" class="numpad-key tabular-nums" data-numpad="${k}">${k}</button>`
                )
                .join("")}
              <button type="button" class="numpad-key numpad-key--action" data-numpad="back" aria-label="Borrar dígito">${PeyIcons.icon("delete", 16)}</button>
            </div>
          </div>

          <!-- Product Quick Selector -->
          <div class="field" style="margin-bottom:16px;">
            <div class="field-label">
              <span>Catálogo rápido o concepto libre</span>
            </div>
            <div class="product-grid">
              ${productos
                .map(
                  (p) => `
                <button type="button" class="product-tile ${state.selectedProductId === p.id ? "is-selected" : ""}" data-prod-id="${PeyUI.escapeHtml(p.id)}">
                  <div>
                    <div class="product-tile-name">${PeyUI.escapeHtml(p.nombre)}</div>
                    <div class="product-tile-desc">${PeyUI.escapeHtml(p.descripcion)}</div>
                  </div>
                  <div class="product-tile-price tabular-nums">${PeyUI.formatMXN(p.precio_mxn)} <span style="font-size:11px;font-weight:500;color:var(--text-muted);">MXN</span></div>
                </button>`
                )
                .join("")}
              <button type="button" class="product-tile ${state.selectedProductId === "custom" ? "is-selected" : ""}" data-prod-id="custom">
                <div>
                  <div class="product-tile-name">Monto personalizado</div>
                  <div class="product-tile-desc">Captura libre desde el teclado.</div>
                </div>
                <div class="product-tile-price" style="color:var(--turquoise);">Libre</div>
              </button>
            </div>
          </div>

          <!-- Concept, Phone, Name, Expiration -->
          <div class="grid grid-2" style="gap:12px;margin-bottom:14px;">
            <div class="field">
              <label class="field-label" for="chargeTelInput">Teléfono del cliente (10 dígitos)</label>
              <div class="input-icon-wrap">
                <span class="input-icon">${PeyIcons.icon("smartphone", 16)}</span>
                <input id="chargeTelInput" class="input mono" type="tel" maxlength="15" value="${PeyUI.escapeHtml(state.chargeTelefono)}" placeholder="7221234567" />
              </div>
            </div>
            <div class="field">
              <label class="field-label" for="chargeNombreInput">Nombre del cliente (si es nuevo)</label>
              <input id="chargeNombreInput" class="input" type="text" maxlength="100" value="${PeyUI.escapeHtml(state.chargeNombre)}" placeholder="Opcional" />
            </div>
            <div class="field">
              <label class="field-label" for="chargeConceptoInput">Concepto en recibo (máx. 40)</label>
              <input id="chargeConceptoInput" class="input" type="text" maxlength="40" value="${PeyUI.escapeHtml(state.chargeConcepto)}" placeholder="Ej. Latte Sin Culpa" />
            </div>
            <div class="field">
              <label class="field-label" for="chargeExpSelect">Vigencia del cobro CoDi</label>
              <select id="chargeExpSelect" class="select">
                <option value="360" ${Number(state.chargeExpSeconds) === 360 ? "selected" : ""}>6 minutos (estándar CoDi)</option>
                <option value="900" ${Number(state.chargeExpSeconds) === 900 ? "selected" : ""}>15 minutos</option>
                <option value="1800" ${Number(state.chargeExpSeconds) === 1800 ? "selected" : ""}>30 minutos</option>
              </select>
            </div>
          </div>

          <div class="field" style="margin-bottom:16px;">
            <div class="field-label">Modalidad de cobro CoDi</div>
            <div class="channel-cards">
              <button type="button" class="channel-card ${state.chargeCanal === "PN" ? "is-selected" : ""}" data-canal="PN">
                <div class="channel-icon-box">${PeyIcons.icon("smartphone", 18)}</div>
                <div>
                  <div style="font-weight:600;color:var(--text-primary);">Notificación Push (PN)</div>
                  <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">Envía el cobro directo a la app bancaria del cliente.</div>
                </div>
              </button>
              <button type="button" class="channel-card ${state.chargeCanal === "QR" ? "is-selected" : ""}" data-canal="QR">
                <div class="channel-icon-box">${PeyIcons.icon("qr-code", 18)}</div>
                <div>
                  <div style="font-weight:600;color:var(--text-primary);">Código QR en mostrador</div>
                  <div style="font-size:12px;color:var(--text-muted);margin-top:2px;">Genera un QR CoDi dinámico para escanear en caja.</div>
                </div>
              </button>
            </div>
          </div>

          <div class="savings-callout" style="margin-bottom:16px;">
            <div style="display:flex;align-items:center;gap:10px;">
              <span style="color:var(--turquoise);display:inline-flex;">${PeyIcons.icon("coins", 18)}</span>
              <div>
                <div style="font-weight:700;font-size:13px;color:var(--text-primary);">Ahorro estimado en comisiones: <span id="chargeSavingsAmount" class="tabular-nums" style="color:var(--turquoise);">${PeyUI.formatMXN(savings)} MXN</span></div>
                <div style="font-size:12px;color:var(--text-secondary);">Evitas el 4.06% (3.5% + IVA) de una terminal bancaria tradicional.</div>
              </div>
            </div>
            <span class="badge badge-mint">$0.00 CoDi</span>
          </div>

          <button type="button" id="btnCobrarCodi" class="btn btn-primary btn-lg btn-block" ${state.chargeSubmitting ? "disabled" : ""}>
            ${PeyIcons.icon("zap", 18)}
            ${state.chargeSubmitting ? "Enviando solicitud CoDi..." : `Cobrar ${PeyUI.formatMXN(state.chargeMonto)} MXN con CoDi`}
          </button>
        </section>

        <!-- Right: Active Standee + Pipeline Stepper -->
        <div class="span-5" style="display:flex;flex-direction:column;gap:18px;">
          ${
            active
              ? `
            <section class="codi-standee">
              <div class="hero-geo-waves">${PeyUI.geoWavesSvg("standee-live")}</div>
              <div style="position:relative;z-index:2;">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
                  <div class="codi-standee-brand" style="margin-bottom:0;">
                    <img class="brand-logo" src="assets/img/logo.png" alt="" style="width:26px;height:26px;" />
                    <span>PeyPoints</span>
                  </div>
                  ${
                    active.estado === "PENDING" && active.expira_en
                      ? `<span class="badge badge-amber tabular-nums" id="activeChargeCountdown">${PeyIcons.icon("clock", 12)} ${formatRemaining(active.expira_en)}</span>`
                      : PeyUI.statusBadge(active.estado)
                  }
                </div>
                <div style="font-size:13px;color:rgba(255,255,255,0.78);margin-bottom:6px;">
                  ${active.canal === "QR" ? "Cobro con CoDi · Escanea para pagar" : "Cobro Push CoDi enviado"}
                </div>
                <div class="codi-standee-amount tabular-nums">${PeyUI.formatMXN(active.monto_mxn)}</div>
                <div class="codi-standee-currency">MXN · ${PeyUI.escapeHtml(active.num_ref)}</div>

                ${
                  active.qr_data
                    ? `<div class="codi-qr-frame">${PeyQR.renderQrSvg(active.qr_data, 176)}</div>
                       <div style="margin-bottom:10px;">
                         <button type="button" class="btn btn-sm" id="copyQrStrBtn" style="background:rgba(255,255,255,0.14);color:#fff;border-color:rgba(255,255,255,0.22);">
                           ${PeyIcons.icon("copy", 13)} Copiar cadena CoDi
                         </button>
                       </div>`
                    : `<div style="margin:18px auto;padding:14px;border-radius:14px;background:rgba(255,255,255,0.08);max-width:300px;font-size:13px;">
                         Notificación enviada al teléfono <strong class="mono">${PeyUI.escapeHtml(active.cliente_telefono)}</strong>. Esperando confirmación del banco.
                       </div>`
                }

                <div class="codi-standee-merchant">${PeyUI.escapeHtml(merchantName)}</div>
              </div>
            </section>`
              : `
            <section class="codi-standee">
              <div class="hero-geo-waves">${PeyUI.geoWavesSvg("standee-idle")}</div>
              <div style="position:relative;z-index:2;">
                <div class="codi-standee-brand">
                  <img class="brand-logo" src="assets/img/logo.png" alt="" style="width:26px;height:26px;" />
                  <span>PeyPoints CoDi</span>
                </div>
                <div style="font-size:12.5px;color:var(--text-secondary);margin-bottom:6px;">
                  ${state.chargeCanal === "QR" ? "Vista previa · QR dinámico en mostrador" : "Vista previa · Notificación Push bancaria"}
                </div>
                <div id="standeePreviewAmount" class="codi-standee-amount tabular-nums">${PeyUI.formatMXN(state.chargeMonto)}</div>
                <div class="codi-standee-currency">MXN · 0% COMISIÓN</div>
                <div style="margin:18px auto 14px;width:164px;height:164px;border-radius:18px;border:1.5px dashed rgba(255, 190, 59,0.45);background:rgba(15, 11, 26,0.65);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--turquoise);">
                  ${PeyIcons.icon(state.chargeCanal === "QR" ? "qr-code" : "smartphone", 42)}
                  <span style="font-size:11.5px;font-weight:600;color:var(--text-secondary);padding:0 12px;">
                    ${state.chargeCanal === "QR" ? "QR listo al emitir cobro" : "Push al celular al emitir"}
                  </span>
                </div>
                <div class="codi-standee-merchant">${PeyUI.escapeHtml(merchantName)}</div>
              </div>
            </section>`
          }

          <section class="card card--obsidian">
            <div class="card-header">
              <div>
                <h3 class="card-title">Estado de la operación</h3>
                <p class="card-subtitle">Seguimiento real conectado al backend y WebSocket</p>
              </div>
              ${active ? PeyUI.statusBadge(active.estado) : `<span class="badge badge-neutral">Listo</span>`}
            </div>

            ${renderFlowStepper(active)}

            ${
              active && active.nuevo_cupon
                ? `<div class="alert-banner alert-banner--info" style="margin-top:16px;">
                    ${PeyIcons.icon("gift", 18)}
                    <div>
                      <strong>¡Cupón desbloqueado!</strong>
                      <div>Código: <span class="mono" style="font-weight:700;">${PeyUI.escapeHtml(active.nuevo_cupon)}</span></div>
                    </div>
                  </div>`
                : ""
            }

            ${
              active
                ? `<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:18px;padding-top:14px;border-top:1px solid var(--border-subtle);">
                    ${
                      active.estado === "PENDING"
                        ? `
                      ${
                        state.devSimEnabled
                          ? `<button type="button" class="btn btn-mint btn-sm" id="btnSimularActivo">
                              ${PeyIcons.icon("check-circle", 14)} Simular pago (Mock)
                            </button>`
                          : ""
                      }
                      <button type="button" class="btn btn-amber btn-sm" id="btnExpirarActivo">
                        ${PeyIcons.icon("clock", 14)} Expirar
                      </button>
                      <button type="button" class="btn btn-secondary btn-sm" id="btnRefreshActivo">
                        ${PeyIcons.icon("refresh", 14)} Consultar estado
                      </button>
                    `
                        : active.estado === "EXPIRED" || active.estado === "FAILED"
                          ? `<button type="button" class="btn btn-primary btn-sm" id="btnReenviarActivo">
                              ${PeyIcons.icon("send", 14)} Reenviar cobro CoDi
                            </button>`
                          : `<button type="button" class="btn btn-turquoise btn-sm" id="btnVerComprobanteActivo">
                              ${PeyIcons.icon("file-text", 14)} Comprobante digital
                            </button>
                            <button type="button" class="btn btn-secondary btn-sm" data-nav="customers">
                              ${PeyIcons.icon("users", 14)} Ver cliente
                            </button>`
                    }
                  </div>`
                : ""
            }
          </section>
        </div>
      </div>

      <!-- Recent Charge History with Receipt Shortcut -->
      <section class="card card--obsidian">
        <div class="card-header">
          <div>
            <h3 class="card-title">Historial reciente de cobros</h3>
            <p class="card-subtitle">Consulta comprobantes digitales o reenvía órdenes expiradas directamente desde caja.</p>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="live">Ver todos ${PeyIcons.icon("arrow-right", 14)}</button>
        </div>
        ${
          recentCharges.length
            ? `<div class="table-wrap">
                <table class="data-table data-table--compact">
                  <thead>
                    <tr>
                      <th>Referencia</th>
                      <th>Cliente</th>
                      <th>Canal</th>
                      <th>Estado</th>
                      <th class="num">Importe</th>
                      <th>Acción</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${recentCharges
                      .map(
                        (o) => `
                      <tr>
                        <td class="mono" style="font-size:12px;">${PeyUI.escapeHtml(o.num_ref)}</td>
                        <td><strong style="color:var(--text-primary);">${PeyUI.escapeHtml(o.cliente_nombre)}</strong></td>
                        <td><span class="badge badge-neutral">${PeyIcons.icon(o.canal === "QR" ? "qr-code" : "smartphone", 12)} ${o.canal}</span></td>
                        <td>${PeyUI.statusBadge(o.estado)}</td>
                        <td class="num tabular-nums"><strong style="color:var(--text-primary);">${PeyUI.formatMXN(o.monto_mxn)}</strong></td>
                        <td>
                          <button type="button" class="btn btn-secondary btn-sm" data-charge-receipt="${PeyUI.escapeHtml(o.num_ref)}">
                            ${PeyIcons.icon("file-text", 13)} ${o.estado === "PAID" || o.estado === "REWARDED" ? "Comprobante" : "Detalle"}
                          </button>
                        </td>
                      </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
            : PeyUI.emptyState({
                icon: "qr-code",
                title: "Sin cobros emitidos todavía",
                desc: "Captura un importe en el teclado superior para emitir tu primer cobro CoDi.",
              })
        }
      </section>
    `;

    // Live countdown updater for PENDING activeOrder
    if (active && active.estado === "PENDING" && active.expira_en) {
      countdownInterval = setInterval(() => {
        const el = container.querySelector("#activeChargeCountdown");
        if (!el) {
          clearCountdown();
          return;
        }
        el.innerHTML = `${PeyIcons.icon("clock", 12)} ${formatRemaining(active.expira_en)}`;
      }, 1000);
    }

    const syncAmountDisplays = (val) => {
      state.chargeMonto = Math.max(0, Math.min(100000, Number(val || 0)));
      const inputEl = container.querySelector("#chargeMontoInput");
      if (inputEl && document.activeElement !== inputEl) {
        inputEl.value = state.chargeMonto.toFixed(2);
      }
      const heroDisp = container.querySelector("#posAmountDisplay");
      if (heroDisp) {
        heroDisp.innerHTML = `${PeyUI.formatMXN(state.chargeMonto)} <span style="font-size:13px;font-weight:600;color:var(--text-muted);">MXN</span>`;
      }
      const savEl = container.querySelector("#chargeSavingsAmount");
      if (savEl) savEl.textContent = `${PeyUI.formatMXN(PeyUI.calcTpvSavings(state.chargeMonto))} MXN`;
      const prevEl = container.querySelector("#standeePreviewAmount");
      if (prevEl) prevEl.textContent = PeyUI.formatMXN(state.chargeMonto);
      const btn = container.querySelector("#btnCobrarCodi");
      if (btn && !state.chargeSubmitting) {
        btn.innerHTML = `${PeyIcons.icon("zap", 18)} Cobrar ${PeyUI.formatMXN(state.chargeMonto)} MXN con CoDi`;
      }
    };

    container.querySelectorAll("[data-numpad]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.numpad;
        state.selectedProductId = "custom";
        if (numpadBuffer === null) {
          numpadBuffer = "";
        }
        if (key === "back") {
          numpadBuffer = numpadBuffer.slice(0, -1);
        } else if (key === ".") {
          if (!numpadBuffer.includes(".")) numpadBuffer = (numpadBuffer || "0") + ".";
        } else {
          const next = numpadBuffer + key;
          const parts = next.split(".");
          if (parts[1] && parts[1].length > 2) return;
          if (Number(next) > 100000) return;
          numpadBuffer = next;
        }
        const parsed = numpadBuffer === "" || numpadBuffer === "." ? 0 : Number(numpadBuffer);
        syncAmountDisplays(parsed);
        const inp = container.querySelector("#chargeMontoInput");
        if (inp) inp.value = numpadBuffer || "0";
      });
    });

    container.querySelectorAll("[data-quick-add]").forEach((btn) => {
      btn.addEventListener("click", () => {
        numpadBuffer = null;
        state.selectedProductId = "custom";
        syncAmountDisplays(Number(state.chargeMonto || 0) + Number(btn.dataset.quickAdd));
      });
    });

    container.querySelector("[data-quick-clear]")?.addEventListener("click", () => {
      numpadBuffer = "";
      state.selectedProductId = "custom";
      syncAmountDisplays(0);
    });

    container.querySelectorAll("[data-quick-client]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.chargeTelefono = btn.dataset.quickClient;
        state.chargeNombre = btn.dataset.quickName;
        PeyState.notify("charge-client");
      });
    });

    container.querySelectorAll("[data-prod-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        numpadBuffer = null;
        const pid = btn.dataset.prodId;
        state.selectedProductId = pid;
        if (pid !== "custom") {
          const prod = productos.find((p) => p.id === pid);
          if (prod) {
            state.chargeMonto = prod.precio_mxn;
            state.chargeConcepto = prod.nombre;
          }
        }
        PeyState.notify("charge-product");
      });
    });

    container.querySelectorAll("[data-canal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.chargeCanal = btn.dataset.canal;
        PeyState.notify("charge-canal");
      });
    });

    container.querySelector("#chargeMontoInput")?.addEventListener("input", (e) => {
      numpadBuffer = e.target.value;
      state.selectedProductId = "custom";
      syncAmountDisplays(Number(e.target.value || 0));
    });

    container.querySelector("#chargeConceptoInput")?.addEventListener("input", (e) => {
      state.chargeConcepto = e.target.value;
    });

    container.querySelector("#chargeTelInput")?.addEventListener("input", (e) => {
      state.chargeTelefono = e.target.value;
    });

    container.querySelector("#chargeNombreInput")?.addEventListener("input", (e) => {
      state.chargeNombre = e.target.value;
    });

    container.querySelector("#chargeExpSelect")?.addEventListener("change", (e) => {
      state.chargeExpSeconds = Number(e.target.value || 300);
    });

    container.querySelector("#copyQrStrBtn")?.addEventListener("click", () => {
      if (active?.qr_data) PeyUI.copyText(active.qr_data, "Cadena QR CoDi copiada");
    });

    container.querySelector("#btnVerComprobanteActivo")?.addEventListener("click", () => {
      if (active) PeyUI.openReceiptModal(active, merchantName);
    });

    container.querySelectorAll("[data-charge-receipt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ord = (state.ordenes || []).find((x) => x.num_ref === btn.dataset.chargeReceipt);
        if (!ord) return;
        if (ord.estado === "PAID" || ord.estado === "REWARDED") {
          PeyUI.openReceiptModal(ord, merchantName);
        } else {
          PeyUI.openOrderDetailModal(ord, merchantName, {
            onViewClient: (tel) => {
              state.selectedPhone = tel;
              global.PeyApp.navigate("customers");
              global.PeyApp.loadClient(tel);
            },
          });
        }
      });
    });

    container.querySelector("#btnCobrarCodi")?.addEventListener("click", async () => {
      const tel = PeyUI.normalizePhone(state.chargeTelefono);
      const monto = Number(state.chargeMonto);
      const concepto = String(state.chargeConcepto || "").trim();

      if (tel.length !== 10) {
        PeyUI.showToast({
          title: "Teléfono inválido",
          message: "Ingresa un número celular válido de 10 dígitos.",
          type: "error",
        });
        return;
      }
      if (!monto || monto <= 0 || monto > 100000) {
        PeyUI.showToast({
          title: "Importe inválido",
          message: "El monto debe ser mayor a $0.00 y menor o igual a $100,000 MXN.",
          type: "error",
        });
        return;
      }
      if (!concepto) {
        PeyUI.showToast({
          title: "Concepto requerido",
          message: "Escribe un concepto breve para el cobro CoDi.",
          type: "error",
        });
        return;
      }

      const canalLabel = state.chargeCanal === "QR" ? "Código QR en mostrador" : "Notificación Push (PN)";
      const confirmed = await PeyUI.confirmDialog({
        title: "Confirmar cobro CoDi",
        message: `¿Autorizas emitir el cobro de ${PeyUI.formatMXN(monto)} MXN (${concepto.slice(0, 40)}) a ${String(state.chargeNombre || "").trim() || "Cliente"} (${tel}) vía ${canalLabel}?`,
        confirmLabel: `Confirmar ${PeyUI.formatMXN(monto)} MXN`,
      });
      if (!confirmed) return;

      numpadBuffer = null;
      state.chargeSubmitting = true;
      PeyState.notify("charge-submitting");

      try {
        const res = await PeyAPI.cobrar({
          telefono: tel,
          nombre_cliente: String(state.chargeNombre || "").trim() || null,
          monto_mxn: Number(monto.toFixed(2)),
          canal: state.chargeCanal,
          concepto: concepto.slice(0, 40),
          expiracion_segundos: Number(state.chargeExpSeconds || 360),
          confirmado: true,
        });
        state.activeOrder = {
          ...res,
          monto_mxn: Number(monto.toFixed(2)),
          cliente_telefono: tel,
          cliente_nombre: state.chargeNombre || `Cliente ${tel.slice(-4)}`,
          beneficio_otorgado: null,
          nuevo_cupon: null,
        };
        state.selectedPhone = tel;
        PeyUI.showToast({
          title: "Cobro CoDi enviado",
          message: `Orden ${res.num_ref} en estado ${res.estado}`,
          type: "success",
        });
        await Promise.all([
          global.PeyApp.refreshOrders(),
          global.PeyApp.refreshClientes(),
          global.PeyApp.refreshAudit(),
        ]);
      } catch (err) {
        PeyUI.showToast({ title: "No se pudo emitir el cobro", message: err.message, type: "error" });
        await global.PeyApp.refreshAudit();
      } finally {
        state.chargeSubmitting = false;
        PeyState.notify("charge-done");
      }
    });

    container.querySelector("#btnSimularActivo")?.addEventListener("click", async () => {
      if (active) await global.PeyApp.simulateOrderPayment(active.num_ref);
    });
    container.querySelector("#btnExpirarActivo")?.addEventListener("click", async () => {
      if (active) await global.PeyApp.expireOrder(active.num_ref);
    });
    container.querySelector("#btnReenviarActivo")?.addEventListener("click", async () => {
      if (active) await global.PeyApp.reissueOrder(active.num_ref);
    });
    container.querySelector("#btnRefreshActivo")?.addEventListener("click", async () => {
      if (!active) return;
      try {
        const fresh = await PeyAPI.getOrden(active.num_ref);
        state.activeOrder = { ...state.activeOrder, ...fresh };
        await global.PeyApp.refreshOrders();
        PeyUI.showToast({ title: "Estado actualizado", message: `Estado actual: ${fresh.estado}`, type: "info" });
      } catch (err) {
        PeyUI.showToast({ title: "Error al consultar", message: err.message, type: "error" });
      }
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.charge = renderCharge;
})(window);
