/* ==========================================================================
   PeyPoints 3.0 — Módulo 4: Programa de Lealtad (Constructor Avanzado + Holo Pass)
   ========================================================================== */

(function (global) {
  const STRATEGIES = [
    {
      id: "VISITS",
      name: "Sellos por visita",
      desc: "Premia con un cupón automático cada N visitas.",
      icon: "stamp",
      bg: "var(--cyan-soft)",
      color: "var(--cyan-400)",
    },
    {
      id: "POINTS",
      name: "Puntos por compra",
      desc: "Devuelve un porcentaje de cashback en puntos.",
      icon: "coins",
      bg: "var(--turquoise-soft)",
      color: "var(--turquoise)",
    },
    {
      id: "SPEND_GOAL",
      name: "Meta de gasto",
      desc: "Desbloquea un bono al acumular cierto monto MXN.",
      icon: "target",
      bg: "var(--lavender-soft)",
      color: "var(--lavender)",
    },
    {
      id: "MEMBERSHIP",
      name: "Niveles VIP",
      desc: "Ascenso automático Bronce → Plata → Oro.",
      icon: "crown",
      bg: "var(--blue-soft)",
      color: "var(--blue-400)",
    },
  ];

  function ensureDraft(state) {
    if (state.loyaltyDraft) return state.loyaltyDraft;
    const cfg = state.config || {
      nombre_negocio: "Sin Culpa Coffee & Bakery",
      modo_lealtad: "VISITS",
      regla_json: { ...PeyState.PRESETS.VISITS },
      activo: true,
    };
    state.loyaltyDraft = {
      modo_lealtad: cfg.modo_lealtad,
      activo: cfg.activo,
      regla_json: JSON.parse(JSON.stringify(cfg.regla_json || {})),
      showAdvancedJson: false,
      saving: false,
    };
    return state.loyaltyDraft;
  }

  function renderStrategyFields(draft) {
    const r = draft.regla_json || {};
    let modeFields = "";
    if (draft.modo_lealtad === "VISITS") {
      modeFields = `
        <div class="grid grid-2" style="gap:14px;">
          <div class="field">
            <label class="field-label" for="visitasMetaInput">Sellos requeridos (visitas_meta)</label>
            <input id="visitasMetaInput" class="input tabular-nums" type="number" min="1" max="50" value="${Number(r.visitas_meta || 5)}" />
          </div>
          <div class="field">
            <label class="field-label" for="montoMinTicketInput">Ticket mínimo (MXN)</label>
            <input id="montoMinTicketInput" class="input tabular-nums" type="number" step="0.01" min="0.01" value="${Number(r.monto_minimo_ticket ?? r.monto_minimo ?? 0.01)}" />
          </div>
        </div>
        <div class="field" style="margin-top:14px;">
          <label class="field-label" for="premioVisitasInput">Descripción de la recompensa</label>
          <input id="premioVisitasInput" class="input" type="text" maxlength="120" value="${PeyUI.escapeHtml(r.premio_descripcion || "Bebida Gratis de 12 oz")}" />
        </div>
      `;
    } else if (draft.modo_lealtad === "POINTS") {
      const pct = Math.round(Number(r.porcentaje_cashback || 0.05) * 100);
      modeFields = `
        <div class="field">
          <label class="field-label" for="cashbackPctInput">
            <span>Porcentaje de cashback en puntos</span>
            <strong class="tabular-nums" style="color:var(--turquoise);">${pct}%</strong>
          </label>
          <input id="cashbackPctInput" type="range" min="1" max="30" value="${pct}" style="width:100%;accent-color:var(--turquoise);" />
          <div class="field-hint">Ejemplo: en una compra de $100.00 MXN el cliente acumulará ${pct.toFixed(2)} puntos.</div>
        </div>
      `;
    } else if (draft.modo_lealtad === "SPEND_GOAL") {
      modeFields = `
        <div class="grid grid-2" style="gap:14px;">
          <div class="field">
            <label class="field-label" for="spendGoalMetaInput">Meta de gasto acumulado (MXN)</label>
            <div class="input-prefix-wrap">
              <span class="input-prefix">$</span>
              <input id="spendGoalMetaInput" class="input tabular-nums" type="number" step="1" min="1" value="${Number(r.meta_mxn || 500)}" />
            </div>
          </div>
          <div class="field">
            <label class="field-label" for="spendGoalPremioInput">Descripción del bono / recompensa</label>
            <input id="spendGoalPremioInput" class="input" type="text" maxlength="120" value="${PeyUI.escapeHtml(r.premio_descripcion || "Bono de $50 MXN en mostrador")}" />
          </div>
        </div>
      `;
    } else {
      modeFields = `
        <div class="grid grid-2" style="gap:14px;">
          <div class="field">
            <label class="field-label" for="umbralPlataInput">Pagos CoDi para Nivel Plata</label>
            <input id="umbralPlataInput" class="input tabular-nums" type="number" min="1" max="100" value="${Number(r.umbral_plata || 5)}" />
          </div>
          <div class="field">
            <label class="field-label" for="umbralOroInput">Pagos CoDi para Nivel Oro</label>
            <input id="umbralOroInput" class="input tabular-nums" type="number" min="2" max="200" value="${Number(r.umbral_oro || 10)}" />
          </div>
        </div>
        <div class="alert-banner alert-banner--info" style="margin-top:14px;">
          ${PeyIcons.icon("crown", 17)}
          <div>
            <strong>Beneficios por nivel:</strong> Bronce (acumulación estándar) · Plata (10% descuento directo) · Oro (15% descuento permanente y refill ilimitado).
          </div>
        </div>
      `;
    }

    const vigenciaDias = r.vigencia_dias != null ? Number(r.vigencia_dias) : "";
    const limiteMes = r.limite_recompensas_mes != null ? Number(r.limite_recompensas_mes) : "";
    const condiciones = r.condiciones_canje || "";

    return `
      ${modeFields}
      <div style="margin-top:16px;padding-top:16px;border-top:1px solid var(--border-subtle);">
        <div style="font-size:12px;font-weight:700;color:var(--turquoise);text-transform:uppercase;letter-spacing:0.07em;margin-bottom:10px;">
          Condiciones, vigencia y límites
        </div>
        <div class="grid grid-2" style="gap:14px;">
          <div class="field">
            <label class="field-label" for="vigenciaDiasInput">Vigencia de cupones (días)</label>
            <input id="vigenciaDiasInput" class="input tabular-nums" type="number" min="0" max="365" value="${vigenciaDias}" placeholder="Sin vencimiento (0 o vacío)" />
          </div>
          <div class="field">
            <label class="field-label" for="limiteMesInput">Límite recompensas/mes por cliente</label>
            <input id="limiteMesInput" class="input tabular-nums" type="number" min="0" max="100" value="${limiteMes}" placeholder="Sin límite (0 o vacío)" />
          </div>
        </div>
        <div class="field" style="margin-top:12px;">
          <label class="field-label" for="condicionesCanjeInput">Condiciones de canje (visible en wallet)</label>
          <input id="condicionesCanjeInput" class="input" type="text" maxlength="140" value="${PeyUI.escapeHtml(condiciones)}" placeholder="Ej. Válido de lunes a domingo en mostrador. No acumulable." />
        </div>
      </div>
    `;
  }

  function renderPreviewCard(merchantName, draft) {
    const r = draft.regla_json || {};
    const mode = draft.modo_lealtad;
    let body = "";
    if (mode === "VISITS") {
      const total = Math.min(10, Math.max(1, Number(r.visitas_meta || 5)));
      const filled = Math.max(1, total - 1);
      body = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <span style="font-size:12px;color:rgba(250, 247, 242,0.78);">Sellos digitales</span>
          <strong class="tabular-nums" style="font-size:14px;">${filled} / ${total} visitas</strong>
        </div>
        <div class="wallet-stamps" style="grid-template-columns:repeat(${Math.min(5, total)},1fr);">
          ${Array.from({ length: total })
            .map((_, idx) => `<div class="stamp-slot ${idx < filled ? "is-filled" : ""}">${idx < filled ? PeyIcons.icon("coffee", 16) : idx + 1}</div>`)
            .join("")}
        </div>
        <div class="wallet-reward-bar">
          <span class="wallet-reward-pill">${PeyIcons.icon("gift", 14)} Recompensa</span>
          <strong style="text-align:right;">${PeyUI.escapeHtml(r.premio_descripcion || "Bebida Gratis de 12 oz")}</strong>
        </div>
      `;
    } else if (mode === "POINTS") {
      const pct = Math.round(Number(r.porcentaje_cashback || 0.05) * 100);
      body = `
        <div style="font-size:12px;color:rgba(250, 247, 242,0.78);">Saldo en cashback (${pct}% por compra)</div>
        <div style="font-size:2.1rem;font-weight:800;margin:6px 0;" class="tabular-nums">125.50 <span style="font-size:14px;font-weight:600;color:var(--mint);">pts</span></div>
        <div class="wallet-reward-bar">
          <span class="wallet-reward-pill">${PeyIcons.icon("coins", 14)} Cashback</span>
          <span>Acreditado en cada pago CoDi</span>
        </div>
      `;
    } else if (mode === "SPEND_GOAL") {
      const meta = Number(r.meta_mxn || 500);
      const sample = Math.round(meta * 0.72);
      body = `
        <div style="display:flex;justify-content:space-between;font-size:12px;color:rgba(250, 247, 242,0.82);margin-bottom:8px;">
          <span>Gasto acumulado</span>
          <strong class="tabular-nums">${PeyUI.formatMXN(sample)} / ${PeyUI.formatMXN(meta)}</strong>
        </div>
        <div class="progress-track" style="background:rgba(15, 11, 26,0.5);">
          <div class="progress-fill progress-fill--coral" style="width:72%;"></div>
        </div>
        <div class="wallet-reward-bar">
          <span class="wallet-reward-pill">${PeyIcons.icon("target", 14)} Meta</span>
          <strong style="text-align:right;">${PeyUI.escapeHtml(r.premio_descripcion || "Bono de $50 MXN")}</strong>
        </div>
      `;
    } else {
      body = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">
          <div>
            <div style="font-size:12px;color:rgba(250, 247, 242,0.78);">Membresía actual</div>
            <div style="font-size:1.55rem;font-weight:800;">NIVEL PLATA</div>
          </div>
          <span class="badge badge-coral">10% DESC.</span>
        </div>
        <div class="wallet-reward-bar">
          <span class="wallet-reward-pill">${PeyIcons.icon("crown", 14)} Escala VIP</span>
          <span>Plata ${Number(r.umbral_plata || 5)} · Oro ${Number(r.umbral_oro || 10)} pagos</span>
        </div>
      `;
    }

    const extraMeta = [
      r.vigencia_dias > 0 ? `Vigencia: ${r.vigencia_dias} días` : null,
      r.limite_recompensas_mes > 0 ? `Máx. ${r.limite_recompensas_mes}/mes` : null,
    ].filter(Boolean);

    return `
      <div class="holo-pass">
        <div class="holo-pass-waves">${PeyUI.geoWavesSvg("loyalty-preview")}</div>
        <div class="holo-pass-content">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
            <div style="display:flex;align-items:center;gap:10px;">
              <img class="brand-logo" src="assets/img/logo.png" alt="" style="width:28px;height:28px;" />
              <div>
                <div style="font-weight:700;font-size:14px;color:#FAF7F2;">${PeyUI.escapeHtml(merchantName)}</div>
                <div style="font-size:11px;color:rgba(250, 247, 242,0.74);">Tarjeta Digital PeyPoints</div>
              </div>
            </div>
            <span class="holo-chip-mark">
              <span class="badge-dot" style="color:${draft.activo ? "#48E0B2" : "#FBBF24"};"></span>
              ${draft.activo ? "ACTIVO" : "PAUSADO"}
            </span>
          </div>
          <div>${body}</div>
          ${
            extraMeta.length || r.condiciones_canje
              ? `<div style="font-size:11px;color:rgba(250, 247, 242,0.74);border-top:1px solid rgba(255,255,255,0.12);padding-top:8px;">
                  ${extraMeta.length ? `<div><strong>${PeyUI.escapeHtml(extraMeta.join(" · "))}</strong></div>` : ""}
                  ${r.condiciones_canje ? `<div>${PeyUI.escapeHtml(r.condiciones_canje)}</div>` : ""}
                </div>`
              : ""
          }
        </div>
      </div>
    `;
  }

  function renderLoyaltyBuilder(container, state) {
    const draft = ensureDraft(state);
    const merchantName = state.config?.nombre_negocio || "Sin Culpa Coffee & Bakery";

    const lockUntil = state.config?.bloqueado_hasta ? new Date(state.config.bloqueado_hasta) : null;
    const isLocked = Boolean(lockUntil && lockUntil.getTime() > Date.now());
    const periodoDias = Number(draft.periodo_bloqueo_dias ?? state.config?.periodo_bloqueo_dias ?? 30);

    container.innerHTML = `
      <div class="view-header">
        <div>
          <h2 class="view-title">Programa de lealtad</h2>
          <p class="view-desc">Diseña cómo premias a tus clientes en ${PeyUI.escapeHtml(merchantName)} con vigencia, límites y vista previa en tiempo real.</p>
        </div>
        <div class="segmented" role="group" aria-label="Estado del programa">
          <button type="button" class="segmented-btn ${draft.activo ? "is-active" : ""}" data-activo="true">Programa activo</button>
          <button type="button" class="segmented-btn ${!draft.activo ? "is-active" : ""}" data-activo="false">Pausado</button>
        </div>
      </div>
      ${
        isLocked
          ? `<div class="card card--obsidian" style="margin-bottom:16px;border-color:rgba(255,190,59,0.45);">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
                <div style="font-size:13px;color:var(--text-secondary);">
                  <strong style="color:var(--turquoise);">Periodo de permanencia activo:</strong>
                  En producción el modo y metas numéricas permanecen bloqueados hasta <strong>${PeyUI.formatDateTime(state.config.bloqueado_hasta)}</strong> (puedes seguir editando textos, vigencia y condiciones).
                </div>
                <span class="badge badge-amber">${periodoDias} días</span>
              </div>
            </div>`
          : ""
      }

      <div class="grid grid-12">
        <div class="span-7" style="display:flex;flex-direction:column;gap:18px;">
          <section class="card">
            <div class="card-header">
              <div>
                <h3 class="card-title">1. Elige la modalidad de recompensa</h3>
                <p class="card-subtitle">El motor Strategy evaluará esta regla automáticamente en cada webhook confirmado.</p>
              </div>
            </div>

            <div class="strategy-grid">
              ${STRATEGIES.map(
                (s) => `
                <button type="button" class="strategy-card ${draft.modo_lealtad === s.id ? "is-selected" : ""}" data-strategy="${s.id}">
                  <div style="display:flex;align-items:center;justify-content:space-between;width:100%;">
                    <div class="strategy-icon" style="background:${s.bg};color:${s.color};">${PeyIcons.icon(s.icon, 20)}</div>
                    ${draft.modo_lealtad === s.id ? `<span class="badge badge-turquoise">Seleccionado</span>` : ""}
                  </div>
                  <div>
                    <div style="font-weight:700;color:var(--text-primary);font-size:15px;">${s.name}</div>
                    <div style="font-size:12px;color:var(--text-muted);margin-top:3px;line-height:1.4;">${s.desc}</div>
                  </div>
                </button>`
              ).join("")}
            </div>
          </section>

          <section class="card">
            <div class="card-header">
              <div>
                <h3 class="card-title">2. Reglas, vigencia y condiciones</h3>
                <p class="card-subtitle">Comercio: <strong>${PeyUI.escapeHtml(merchantName)}</strong></p>
              </div>
              <button type="button" class="btn btn-tertiary btn-sm" id="toggleAdvJsonBtn">
                ${PeyIcons.icon("terminal", 14)} ${draft.showAdvancedJson ? "Ocultar JSON" : "Ver JSON"}
              </button>
            </div>

            <div id="strategyFieldsWrap">${renderStrategyFields(draft)}</div>

            <div class="field" style="margin-top:16px;padding-top:14px;border-top:1px solid var(--border-subtle);">
              <label class="field-label" for="periodoBloqueoInput">Periodo de permanencia en producción (30 a 365 días)</label>
              <input id="periodoBloqueoInput" class="input" type="number" min="30" max="365" value="${periodoDias}" />
            </div>

            ${
              draft.showAdvancedJson
                ? `<div class="field" style="margin-top:16px;padding-top:14px;border-top:1px solid var(--border-subtle);">
                    <label class="field-label" for="rawReglaJsonInput">regla_json (sincronizado)</label>
                    <textarea id="rawReglaJsonInput" class="textarea mono" rows="4">${PeyUI.escapeHtml(JSON.stringify(draft.regla_json, null, 2))}</textarea>
                  </div>`
                : ""
            }

            <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:20px;padding-top:16px;border-top:1px solid var(--border-subtle);">
              <button type="button" class="btn btn-secondary" id="resetPresetBtn">Restaurar preset</button>
              <button type="button" class="btn btn-primary" id="saveLoyaltyBtn" ${draft.saving ? "disabled" : ""}>
                ${PeyIcons.icon("check", 16)} ${draft.saving ? "Guardando..." : "Guardar programa de lealtad"}
              </button>
            </div>
          </section>
        </div>

        <!-- Live Consumer Card Preview -->
        <div class="span-5" style="display:flex;flex-direction:column;gap:16px;">
          <section class="card card--elevated">
            <div class="card-header">
              <div>
                <h3 class="card-title">Vista previa holográfica</h3>
                <p class="card-subtitle">Así lucirá el pass digital desde el celular del consumidor</p>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" data-nav="wallet">Abrir wallet</button>
            </div>
            <div id="loyaltyPreviewWrap">${renderPreviewCard(merchantName, draft)}</div>
          </section>

          <section class="card card--obsidian">
            <div class="card-header" style="margin-bottom:10px;">
              <div>
                <h3 class="card-title">Impacto operativo en caja</h3>
                <p class="card-subtitle">Cómo procesa el motor esta regla en cada pago CoDi</p>
              </div>
            </div>
            <div style="display:flex;flex-direction:column;gap:10px;font-size:13px;color:var(--text-secondary);">
              <div style="display:flex;gap:10px;align-items:flex-start;">
                <span style="color:var(--turquoise);margin-top:2px;">${PeyIcons.icon("check-circle", 16)}</span>
                <span>Evaluación idempotente automática al recibir el webhook de confirmación de Pey.</span>
              </div>
              <div style="display:flex;gap:10px;align-items:flex-start;">
                <span style="color:var(--lavender);margin-top:2px;">${PeyIcons.icon("gift", 16)}</span>
                <span>Emisión instantánea de cupones con vigencia y límite mensual respetados por el motor.</span>
              </div>
              <div style="display:flex;gap:10px;align-items:flex-start;">
                <span style="color:var(--cyan-400);margin-top:2px;">${PeyIcons.icon("shield-check", 16)}</span>
                <span>Cada actualización queda registrada automáticamente en Auditoría técnica.</span>
              </div>
            </div>
          </section>
        </div>
      </div>
    `;

    const refreshPreview = () => {
      const previewEl = container.querySelector("#loyaltyPreviewWrap");
      if (previewEl) previewEl.innerHTML = renderPreviewCard(merchantName, draft);
      const rawInput = container.querySelector("#rawReglaJsonInput");
      if (rawInput) rawInput.value = JSON.stringify(draft.regla_json, null, 2);
    };

    container.querySelectorAll("[data-activo]").forEach((btn) => {
      btn.addEventListener("click", () => {
        draft.activo = btn.dataset.activo === "true";
        PeyState.notify("loyalty-draft");
      });
    });

    container.querySelectorAll("[data-strategy]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.strategy;
        draft.modo_lealtad = mode;
        draft.regla_json = { ...PeyState.PRESETS[mode] };
        PeyState.notify("loyalty-draft");
      });
    });

    container.querySelector("#toggleAdvJsonBtn")?.addEventListener("click", () => {
      draft.showAdvancedJson = !draft.showAdvancedJson;
      PeyState.notify("loyalty-draft");
    });

    container.querySelector("#resetPresetBtn")?.addEventListener("click", () => {
      draft.regla_json = { ...PeyState.PRESETS[draft.modo_lealtad] };
      PeyState.notify("loyalty-draft");
    });

    container.querySelector("#visitasMetaInput")?.addEventListener("input", (e) => {
      draft.regla_json.visitas_meta = Math.max(1, Number(e.target.value || 1));
      refreshPreview();
    });
    container.querySelector("#montoMinTicketInput")?.addEventListener("input", (e) => {
      draft.regla_json.monto_minimo_ticket = Math.max(0.01, Number(e.target.value || 0.01));
      refreshPreview();
    });
    container.querySelector("#premioVisitasInput")?.addEventListener("input", (e) => {
      draft.regla_json.premio_descripcion = e.target.value;
      refreshPreview();
    });
    container.querySelector("#cashbackPctInput")?.addEventListener("input", (e) => {
      const pct = Number(e.target.value || 5);
      draft.regla_json.porcentaje_cashback = Number((pct / 100).toFixed(2));
      const labelStrong = container.querySelector("label[for='cashbackPctInput'] strong");
      if (labelStrong) labelStrong.textContent = `${pct}%`;
      refreshPreview();
    });
    container.querySelector("#spendGoalMetaInput")?.addEventListener("input", (e) => {
      draft.regla_json.meta_mxn = Math.max(1, Number(e.target.value || 1));
      refreshPreview();
    });
    container.querySelector("#spendGoalPremioInput")?.addEventListener("input", (e) => {
      draft.regla_json.premio_descripcion = e.target.value;
      refreshPreview();
    });
    container.querySelector("#umbralPlataInput")?.addEventListener("input", (e) => {
      draft.regla_json.umbral_plata = Math.max(1, Number(e.target.value || 1));
      refreshPreview();
    });
    container.querySelector("#umbralOroInput")?.addEventListener("input", (e) => {
      draft.regla_json.umbral_oro = Math.max(2, Number(e.target.value || 2));
      refreshPreview();
    });

    container.querySelector("#vigenciaDiasInput")?.addEventListener("input", (e) => {
      const val = Number(e.target.value || 0);
      if (val > 0) draft.regla_json.vigencia_dias = val;
      else delete draft.regla_json.vigencia_dias;
      refreshPreview();
    });
    container.querySelector("#limiteMesInput")?.addEventListener("input", (e) => {
      const val = Number(e.target.value || 0);
      if (val > 0) draft.regla_json.limite_recompensas_mes = val;
      else delete draft.regla_json.limite_recompensas_mes;
      refreshPreview();
    });
    container.querySelector("#condicionesCanjeInput")?.addEventListener("input", (e) => {
      const val = e.target.value.trim();
      if (val) draft.regla_json.condiciones_canje = e.target.value;
      else delete draft.regla_json.condiciones_canje;
      refreshPreview();
    });

    container.querySelector("#rawReglaJsonInput")?.addEventListener("change", (e) => {
      try {
        draft.regla_json = JSON.parse(e.target.value);
        refreshPreview();
      } catch (_) {
        PeyUI.showToast({ title: "JSON inválido", message: "Revisa la sintaxis de regla_json.", type: "warn" });
      }
    });

    container.querySelector("#periodoBloqueoInput")?.addEventListener("input", (e) => {
      draft.periodo_bloqueo_dias = Math.min(365, Math.max(30, Number(e.target.value || 30)));
    });

    container.querySelector("#saveLoyaltyBtn")?.addEventListener("click", async () => {
      draft.saving = true;
      PeyState.notify("loyalty-saving");
      try {
        const res = await PeyAPI.updateNegocioConfig({
          modo_lealtad: draft.modo_lealtad,
          activo: draft.activo,
          regla_json: draft.regla_json,
          periodo_bloqueo_dias: Number(draft.periodo_bloqueo_dias ?? state.config?.periodo_bloqueo_dias ?? 30),
        });
        state.config = res;
        state.loyaltyDraft = null;
        PeyUI.showToast({
          title: "Programa actualizado",
          message: `Modo ${PeyUI.modeLabel(res.modo_lealtad)} guardado en el servidor.`,
          type: "success",
        });
        await global.PeyApp.refreshAudit();
        if (state.selectedPhone) await global.PeyApp.loadClient(state.selectedPhone);
      } catch (err) {
        PeyUI.showToast({ title: "No se pudo guardar", message: err.message, type: "error" });
      } finally {
        if (state.loyaltyDraft) state.loyaltyDraft.saving = false;
        PeyState.notify("loyalty-saved");
      }
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.loyalty = renderLoyaltyBuilder;
})(window);
