/* ==========================================================================
   PeyPoints 3.0 — Módulo 6: Tarjeta del Cliente (Holographic Digital Wallet)
   ========================================================================== */

(function (global) {
  function renderWallet(container, state) {
    const c = state.clientData;
    const merchantName = state.config?.nombre_negocio || "Sin Culpa Coffee & Bakery";
    const rule = state.config?.regla_json || {};
    const knownClients = PeyState.getKnownClients();

    let heroStatsHtml = "";
    let progressPct = 0;
    let progressLabel = "";
    let capsuleMainTitle = "";
    let capsuleMainValue = "";

    if (c) {
      const p = c.progreso;
      if (c.modo_actual === "VISITS") {
        const meta = Math.max(1, p.visitas_meta);
        progressPct = Math.min(100, Math.round((p.visitas_acumuladas / meta) * 100));
        progressLabel =
          p.visitas_restantes === 0
            ? "¡Recompensa lista en tu próxima compra!"
            : `Te faltan ${p.visitas_restantes} sello(s) para tu premio`;
        capsuleMainValue = `${p.visitas_acumuladas} / ${meta}`;
        capsuleMainTitle = "Sellos digitales actuales";
        heroStatsHtml = `
          <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:12px;">
            <div>
              <div style="font-size:12px;color:rgba(250, 247, 242,0.74);">Tus sellos digitales</div>
              <div class="tabular-nums" style="font-size:2.1rem;font-weight:800;line-height:1.1;">${p.visitas_acumuladas} / ${meta}</div>
            </div>
            ${PeyUI.vipBadge(p.nivel_vip)}
          </div>
          <div class="wallet-stamps" style="grid-template-columns:repeat(${Math.min(5, meta)},1fr);">
            ${Array.from({ length: meta })
              .map((_, idx) => {
                const filled = idx < p.visitas_acumuladas;
                const justEarned = state.lastRewardPhone === c.telefono && idx === p.visitas_acumuladas - 1;
                return `<div class="stamp-slot ${filled ? "is-filled" : ""} ${justEarned ? "is-just-earned" : ""}">${filled ? PeyIcons.icon("coffee", 16) : idx + 1}</div>`;
              })
              .join("")}
          </div>
          <div class="wallet-reward-bar">
            <span class="wallet-reward-pill">${PeyIcons.icon("gift", 14)} Premio</span>
            <strong style="text-align:right;">${PeyUI.escapeHtml(rule.premio_descripcion || "Recompensa por visitas")}</strong>
          </div>
        `;
      } else if (c.modo_actual === "POINTS") {
        progressPct = Math.min(100, Math.max(10, Math.round(p.puntos_saldo)));
        progressLabel = "Saldo disponible para canjear en mostrador";
        capsuleMainValue = `${Number(p.puntos_saldo).toFixed(2)} pts`;
        capsuleMainTitle = "Puntos actuales";
        heroStatsHtml = `
          <div style="display:flex;justify-content:space-between;align-items:flex-end;">
            <div>
              <div style="font-size:12px;color:rgba(250, 247, 242,0.74);">Puntos acumulados</div>
              <div class="tabular-nums" style="font-size:2.25rem;font-weight:800;line-height:1.1;">${Number(p.puntos_saldo).toFixed(2)} <span style="font-size:14px;color:var(--mint);">pts</span></div>
            </div>
            ${PeyUI.vipBadge(p.nivel_vip)}
          </div>
          <div class="wallet-reward-bar">
            <span class="wallet-reward-pill">${PeyIcons.icon("coins", 14)} Cashback</span>
            <span>Acumula puntos en cada compra CoDi</span>
          </div>
        `;
      } else if (c.modo_actual === "SPEND_GOAL") {
        const meta = Math.max(1, p.meta_mxn);
        progressPct = Math.min(100, Math.round((p.gasto_acumulado_mxn / meta) * 100));
        const rem = Math.max(0, meta - p.gasto_acumulado_mxn);
        progressLabel = `Te faltan ${PeyUI.formatMXN(rem)} MXN para tu bono`;
        capsuleMainValue = `${PeyUI.formatMXN(p.gasto_acumulado_mxn)}`;
        capsuleMainTitle = `Meta: ${PeyUI.formatMXN(meta)}`;
        heroStatsHtml = `
          <div style="display:flex;justify-content:space-between;align-items:flex-end;">
            <div>
              <div style="font-size:12px;color:rgba(250, 247, 242,0.74);">Meta de consumo</div>
              <div class="tabular-nums" style="font-size:1.85rem;font-weight:800;line-height:1.1;">${PeyUI.formatMXN(p.gasto_acumulado_mxn)} <span style="font-size:13px;font-weight:500;">/ ${PeyUI.formatMXN(meta)}</span></div>
            </div>
            ${PeyUI.vipBadge(p.nivel_vip)}
          </div>
          <div class="wallet-reward-bar">
            <span class="wallet-reward-pill">${PeyIcons.icon("target", 14)} Recompensa</span>
            <strong style="text-align:right;">${PeyUI.escapeHtml(rule.premio_descripcion || "Bono por consumo")}</strong>
          </div>
        `;
      } else {
        progressPct = p.nivel_vip === "ORO" ? 100 : p.nivel_vip === "PLATA" ? 66 : 33;
        progressLabel =
          p.nivel_vip === "ORO"
            ? "15% de descuento permanente y refill ilimitado"
            : p.nivel_vip === "PLATA"
              ? "10% de descuento directo en mostrador"
              : "Sigue pagando con CoDi para subir a Nivel Plata";
        capsuleMainValue = `${PeyUI.escapeHtml(p.nivel_vip)}`;
        capsuleMainTitle = "Membresía VIP actual";
        heroStatsHtml = `
          <div style="display:flex;justify-content:space-between;align-items:flex-end;">
            <div>
              <div style="font-size:12px;color:rgba(250, 247, 242,0.74);">Membresía VIP</div>
              <div style="font-size:1.95rem;font-weight:800;line-height:1.1;">NIVEL ${PeyUI.escapeHtml(p.nivel_vip)}</div>
            </div>
            ${PeyUI.vipBadge(p.nivel_vip)}
          </div>
          <div class="wallet-reward-bar">
            <span class="wallet-reward-pill">${PeyIcons.icon("crown", 14)} Privilegio</span>
            <span style="text-align:right;">${PeyUI.escapeHtml(progressLabel)}</span>
          </div>
        `;
      }
    }

    container.innerHTML = `
      <div class="wallet-shell">
        <!-- Quick Consumer Phone Selector -->
        <div class="card card--obsidian" style="padding:14px 16px;">
          <div style="display:flex;gap:8px;align-items:center;">
            <div class="input-icon-wrap" style="flex:1;">
              <span class="input-icon">${PeyIcons.icon("smartphone", 15)}</span>
              <input id="walletPhoneInput" class="input mono" type="tel" maxlength="15" value="${PeyUI.escapeHtml(state.selectedPhone)}" placeholder="Tu teléfono (10 dígitos)" />
            </div>
            <button type="button" class="btn btn-primary" id="btnWalletSearch">Consultar</button>
          </div>
          <div class="client-chip-list" style="margin-top:10px;">
            ${knownClients
              .slice(0, 3)
              .map(
                (kc) => `
              <button type="button" class="client-chip ${state.selectedPhone === kc.telefono ? "is-active" : ""}" data-wallet-phone="${PeyUI.escapeHtml(kc.telefono)}">
                ${PeyUI.escapeHtml(kc.nombre.split(" ")[0])} (${kc.telefono.slice(-4)})
              </button>`
              )
              .join("")}
          </div>
        </div>

        ${
          state.clientLoading
            ? PeyUI.skeletonCards(2)
            : state.clientError || !c
              ? `<section class="card">${PeyUI.emptyState({
                  icon: "wallet",
                  title: "Tarjeta no encontrada",
                  desc: state.clientError || "Ingresa un número celular registrado para consultar tu tarjeta digital.",
                })}</section>`
              : `
          <!-- Futuristic Holographic Collectible Loyalty Pass -->
          <section class="holo-pass" aria-label="Tarjeta digital de lealtad">
            <div class="holo-pass-waves">${PeyUI.geoWavesSvg("wallet-pass")}</div>
            <div class="holo-pass-content">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">
                <div style="display:flex;align-items:center;gap:10px;">
                  <img class="brand-logo" src="assets/img/logo.png" alt="" style="width:34px;height:34px;" />
                  <div>
                    <div style="font-weight:700;font-size:15px;color:#FAF7F2;">${PeyUI.escapeHtml(merchantName)}</div>
                    <div style="font-size:12px;color:rgba(250, 247, 242,0.82);">${PeyUI.escapeHtml(c.nombre)} · <span class="mono">${PeyUI.escapeHtml(c.telefono)}</span></div>
                  </div>
                </div>
                <span class="holo-chip-mark">${PeyIcons.icon("sparkles", 12)} ${PeyUI.escapeHtml(PeyUI.modeLabel(c.modo_actual))}</span>
              </div>

              <div style="margin-top:8px;">
                ${heroStatsHtml}
              </div>
            </div>
          </section>

          <!-- Village Key Inspired Aurora Loyalty Capsules -->
          <section style="display:flex;flex-direction:column;gap:12px;" aria-label="Resumen de beneficios">
            <div class="holo-aura-capsule">
              <div>
                <div class="tabular-nums" style="font-size:1.7rem;font-weight:800;line-height:1.1;color:var(--text-primary);">${capsuleMainValue}</div>
                <div style="font-size:12.5px;color:var(--text-secondary);margin-top:3px;">${PeyUI.escapeHtml(capsuleMainTitle)}</div>
              </div>
              <div class="holo-orb-slot" aria-hidden="true">${PeyUI.holoOrbSvg("orb", "w-orb")}</div>
            </div>

            <div class="holo-aura-capsule holo-aura-capsule--coral">
              <div>
                <div style="font-size:1.35rem;font-weight:800;line-height:1.15;color:var(--text-primary);">${PeyUI.escapeHtml(c.progreso.nivel_vip)} <span style="font-size:12.5px;font-weight:600;color:var(--coral);">· ${PeyUI.formatMXN(c.progreso.gasto_acumulado_mxn)} acum.</span></div>
                <div style="font-size:12.5px;color:var(--text-secondary);margin-top:3px;">Puntos acumulados: <strong class="tabular-nums" style="color:var(--turquoise);">${Number(c.progreso.puntos_saldo).toFixed(2)} pts</strong></div>
              </div>
              <div class="holo-orb-slot" aria-hidden="true">${PeyUI.holoOrbSvg("disc", "w-disc")}</div>
            </div>

            <div class="holo-aura-capsule holo-aura-capsule--mint">
              <div style="min-width:0;flex:1;">
                <div style="font-size:14px;font-weight:700;color:var(--text-primary);margin-bottom:3px;">Siguiente recompensa</div>
                <div style="font-size:12.5px;color:var(--text-secondary);">${PeyUI.escapeHtml(progressLabel)}</div>
                ${
                  rule.condiciones_canje || rule.vigencia_dias > 0
                    ? `<div style="font-size:11px;color:var(--turquoise);margin-top:4px;">
                        ${rule.vigencia_dias > 0 ? `Vigencia: ${rule.vigencia_dias} días` : ""}
                        ${rule.vigencia_dias > 0 && rule.condiciones_canje ? " · " : ""}
                        ${PeyUI.escapeHtml(rule.condiciones_canje || "")}
                      </div>`
                    : ""
                }
              </div>
              <div style="flex-shrink:0;">
                ${PeyCharts.renderProgressRingSvg(progressPct, 64, 6, "#FFBE3B")}
              </div>
            </div>
          </section>

          <!-- Available & Historical Coupons -->
          <section class="card card--elevated">
            <div class="card-header">
              <div>
                <h3 class="card-title">Beneficios y cupones</h3>
                <p class="card-subtitle">Muestra el QR en caja para hacer válido tu premio</p>
              </div>
              <div class="segmented" role="tablist" aria-label="Filtrar cupones">
                <button type="button" class="segmented-btn ${state.walletCouponTab === "AVAILABLE" ? "is-active" : ""}" data-wallet-coupon-tab="AVAILABLE">Disponibles (${c.cupones_activos.length})</button>
                <button type="button" class="segmented-btn ${state.walletCouponTab === "HISTORY" ? "is-active" : ""}" data-wallet-coupon-tab="HISTORY">Canjeados (${(c.cupones_historial || []).filter((x) => x.canjeado).length})</button>
              </div>
            </div>
            ${
              state.walletCouponTab === "AVAILABLE"
                ? c.cupones_activos.length
                  ? `<div style="display:flex;flex-direction:column;gap:10px;">
                      ${c.cupones_activos
                        .map(
                          (cp) => `
                        <div class="coupon-card">
                          <div>
                            <div class="mono" style="font-weight:700;color:var(--turquoise);">${PeyUI.escapeHtml(cp.codigo_cupon)}</div>
                            <div style="font-size:13px;color:var(--text-primary);">${PeyUI.escapeHtml(cp.descripcion)}</div>
                            ${cp.expira_en ? `<div style="font-size:11px;color:var(--text-muted);margin-top:2px;">Vence: ${PeyUI.formatDateTime(cp.expira_en)}</div>` : ""}
                          </div>
                          <button type="button" class="btn btn-primary btn-sm" data-show-coupon-qr="${PeyUI.escapeHtml(cp.codigo_cupon)}" data-coupon-desc="${PeyUI.escapeHtml(cp.descripcion)}">
                            ${PeyIcons.icon("qr-code", 14)} Mostrar QR
                          </button>
                        </div>`
                        )
                        .join("")}
                    </div>`
                  : PeyUI.emptyState({
                      icon: "gift",
                      title: "Aún no tienes cupones disponibles",
                      desc: "Cada compra pagada con CoDi te acerca a tu próxima recompensa.",
                    })
                : (() => {
                    const redeemed = (c.cupones_historial || []).filter((x) => x.canjeado);
                    return redeemed.length
                      ? `<div style="display:flex;flex-direction:column;gap:10px;">
                          ${redeemed
                            .map(
                              (cp) => `
                            <div class="coupon-card" style="opacity:0.78;border-color:var(--border-subtle);background:rgba(15, 11, 26,0.7);">
                              <div>
                                <div class="mono" style="font-weight:700;color:var(--text-secondary);">${PeyUI.escapeHtml(cp.codigo_cupon)}</div>
                                <div style="font-size:13px;color:var(--text-primary);">${PeyUI.escapeHtml(cp.descripcion)}</div>
                                <div style="font-size:11px;color:var(--mint);margin-top:2px;">Canjeado ${cp.canjeado_en ? PeyUI.formatDateTime(cp.canjeado_en) : ""}</div>
                              </div>
                              <span class="badge badge-mint">Canjeado</span>
                            </div>`
                            )
                            .join("")}
                        </div>`
                      : PeyUI.emptyState({
                          icon: "check-circle",
                          title: "Sin cupones canjeados aún",
                          desc: "Cuando uses un beneficio en caja aparecerá aquí en tu historial.",
                        });
                  })()
            }
          </section>

          <!-- Recent Activity -->
          <section class="card card--obsidian">
            <div class="card-header">
              <div>
                <h3 class="card-title">Historial de actividad</h3>
                <p class="card-subtitle">Tus pagos recientes en ${PeyUI.escapeHtml(merchantName)}</p>
              </div>
            </div>
            ${
              c.historial_reciente.length
                ? `<div class="movement-list">
                    ${c.historial_reciente
                      .map(
                        (h) => `
                      <div class="movement-row" style="grid-template-columns:1fr auto;">
                        <div>
                          <div style="font-weight:600;font-size:13px;color:var(--text-primary);">${PeyUI.escapeHtml(h.beneficio_otorgado || "Pago CoDi confirmado")}</div>
                          <div style="font-size:12px;color:var(--text-muted);">${PeyUI.formatDateTime(h.date_paid)} · <span class="mono">${PeyUI.escapeHtml(h.num_ref)}</span></div>
                        </div>
                        <div class="movement-amount tabular-nums">${PeyUI.formatMXN(h.monto_mxn)}</div>
                      </div>`
                      )
                      .join("")}
                  </div>`
                : `<p style="font-size:13px;color:var(--text-muted);">Sin movimientos confirmados registrados aún.</p>`
            }
          </section>
          `
        }
      </div>
    `;

    const doLookup = () => {
      const tel = PeyUI.normalizePhone(container.querySelector("#walletPhoneInput")?.value || "");
      if (tel.length !== 10) {
        PeyUI.showToast({ title: "Teléfono inválido", message: "Ingresa 10 dígitos.", type: "error" });
        return;
      }
      state.selectedPhone = tel;
      global.PeyApp.loadClient(tel);
    };

    container.querySelector("#btnWalletSearch")?.addEventListener("click", doLookup);
    container.querySelector("#walletPhoneInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") doLookup();
    });

    container.querySelectorAll("[data-wallet-phone]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedPhone = btn.dataset.walletPhone;
        global.PeyApp.loadClient(btn.dataset.walletPhone);
      });
    });

    container.querySelectorAll("[data-wallet-coupon-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.walletCouponTab = btn.dataset.walletCouponTab;
        PeyState.notify("wallet-coupon-tab");
      });
    });

    container.querySelectorAll("[data-show-coupon-qr]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const code = btn.dataset.showCouponQr;
        const desc = btn.dataset.couponDesc;
        PeyUI.openModal({
          title: "Presenta este cupón en caja",
          bodyHtml: `
            <div style="text-align:center;">
              <div style="font-size:14px;color:#D6CEE8;margin-bottom:14px;">${PeyUI.escapeHtml(desc)}</div>
              <div style="display:inline-flex;padding:14px;border-radius:18px;background:#fff;box-shadow:0 16px 36px rgba(8, 5, 16,0.55), 0 0 24px rgba(255, 190, 59,0.28);">
                ${PeyQR.renderQrSvg(code, 180)}
              </div>
              <div class="mono" style="margin-top:14px;font-size:18px;font-weight:800;color:#FAF7F2;">${PeyUI.escapeHtml(code)}</div>
            </div>
          `,
        });
      });
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.wallet = renderWallet;
})(window);
