/* ==========================================================================
   PeyPoints 3.0 — Módulo 3: Clientes / CRM (Dribbble Grid + Real DB Insights)
   ========================================================================== */

(function (global) {
  function computeProgress(c) {
    const p = c.progreso;
    const modo = c.modo_actual;
    if (modo === "VISITS") {
      const pct = Math.min(100, Math.round((p.visitas_acumuladas / Math.max(1, p.visitas_meta)) * 100));
      return {
        pct,
        headline: `${p.visitas_acumuladas} de ${p.visitas_meta} sellos`,
        sub:
          p.visitas_restantes === 0
            ? "¡Meta alcanzada! Próximo pago libera cupón."
            : `Faltan ${p.visitas_restantes} visita(s) para su recompensa.`,
      };
    }
    if (modo === "SPEND_GOAL") {
      const pct = Math.min(100, Math.round((p.gasto_acumulado_mxn / Math.max(1, p.meta_mxn)) * 100));
      const rem = Math.max(0, p.meta_mxn - p.gasto_acumulado_mxn);
      return {
        pct,
        headline: `${PeyUI.formatMXN(p.gasto_acumulado_mxn)} / ${PeyUI.formatMXN(p.meta_mxn)}`,
        sub: `Faltan ${PeyUI.formatMXN(rem)} MXN para desbloquear el bono.`,
      };
    }
    if (modo === "POINTS") {
      return {
        pct: Math.min(100, Math.round(p.puntos_saldo > 0 ? Math.min(100, p.puntos_saldo) : 12)),
        headline: `${Number(p.puntos_saldo).toFixed(2)} pts`,
        sub: "Saldo acumulado por cashback CoDi disponible en mostrador.",
      };
    }
    const levelPct = p.nivel_vip === "ORO" ? 100 : p.nivel_vip === "PLATA" ? 66 : 33;
    return {
      pct: levelPct,
      headline: `Nivel ${p.nivel_vip}`,
      sub: `${c.historial_reciente.length} pago(s) recientes registrados en CoDi.`,
    };
  }

  function filterCrmClients(clients, search, segment) {
    const q = String(search || "").trim().toLowerCase();
    return (clients || []).filter((kc) => {
      if (segment === "VIP" && kc.nivel_vip !== "PLATA" && kc.nivel_vip !== "ORO") return false;
      if (segment === "COUPONS" && (kc.cupones_disponibles || 0) <= 0) return false;
      if (segment === "RECURRENT" && (kc.total_compras || 0) < 2) return false;
      if (segment === "NEW" && (kc.total_compras || 0) > 1) return false;
      if (!q) return true;
      return (
        String(kc.nombre || "").toLowerCase().includes(q) ||
        String(kc.telefono || "").includes(q)
      );
    });
  }

  function buildCrmDirectoryHtml(state) {
    const allClients = state.clientes || [];
    const filtered = filterCrmClients(allClients, state.customerSearch, state.customerSegment);
    if (!filtered.length) {
      return PeyUI.emptyState({
        icon: "users",
        title: "Sin clientes con este filtro",
        desc: "Prueba otro segmento o busca directamente por número celular de 10 dígitos.",
      });
    }
    return `
      <div class="crm-client-grid">
        ${filtered
          .map((kc) => {
            const initials = String(kc.nombre || "C")
              .split(" ")
              .slice(0, 2)
              .map((w) => w.charAt(0).toUpperCase())
              .join("");
            const isSel = state.selectedPhone === kc.telefono;
            const lastDate = kc.ultima_actividad
              ? new Date(kc.ultima_actividad).toLocaleDateString("es-MX", { day: "numeric", month: "short" })
              : "Sin pagos";
            return `
              <button type="button" class="crm-client-card ${isSel ? "is-selected" : ""}" data-select-phone="${PeyUI.escapeHtml(kc.telefono)}">
                <div class="crm-avatar-ring">
                  <div class="crm-avatar-inner">${PeyUI.escapeHtml(initials || "C")}</div>
                </div>
                <div>
                  <div style="font-weight:700;font-size:14px;color:var(--text-primary);">${PeyUI.escapeHtml(kc.nombre)}</div>
                  <div class="mono" style="font-size:11.5px;color:var(--text-muted);margin-top:2px;">${PeyUI.escapeHtml(kc.telefono)}</div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:center;">
                  <span class="badge ${kc.nivel_vip === "ORO" ? "badge-amber" : kc.nivel_vip === "PLATA" ? "badge-turquoise" : "badge-neutral"}">${PeyUI.escapeHtml(kc.estado_cliente || kc.nivel_vip)}</span>
                  ${kc.cupones_disponibles > 0 ? `<span class="badge badge-coral">${kc.cupones_disponibles} cupón</span>` : ""}
                </div>
                <div class="crm-card-metrics">
                  <div>
                    <span>Compras</span>
                    <strong class="tabular-nums">${kc.total_compras}</strong>
                  </div>
                  <div>
                    <span>Última</span>
                    <strong>${PeyUI.escapeHtml(lastDate)}</strong>
                  </div>
                  <div>
                    <span>Gasto</span>
                    <strong class="tabular-nums" style="color:var(--turquoise);">${PeyUI.formatMXN(kc.importe_acumulado_real, 0)}</strong>
                  </div>
                </div>
              </button>`;
          })
          .join("")}
      </div>
    `;
  }

  function renderCustomers(container, state) {
    const allClients = state.clientes || [];
    const activeCount = allClients.filter((c) => c.total_compras > 0).length;
    const withCouponsCount = allClients.filter((c) => c.cupones_disponibles > 0).length;
    const totalCount = Math.max(1, allClients.length);
    const activeSharePct = Math.round((activeCount / totalCount) * 100);

    const bronceCount = allClients.filter((c) => c.nivel_vip === "BRONCE").length;
    const plataCount = allClients.filter((c) => c.nivel_vip === "PLATA").length;
    const oroCount = allClients.filter((c) => c.nivel_vip === "ORO").length;

    const c = state.clientData;
    const prog = c ? computeProgress(c) : null;

    container.innerHTML = `
      <div class="view-header">
        <div>
          <h2 class="view-title">Clientes y CRM</h2>
          <p class="view-desc">Directorio en tiempo real, segmentación de clientes, perfil financiero y canje de cupones.</p>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button type="button" class="btn btn-secondary btn-sm" id="btnRefreshClientes">
            ${PeyIcons.icon("refresh", 14)} Actualizar CRM
          </button>
          <button type="button" class="btn btn-primary btn-sm" id="btnChargeSelectedClient">
            ${PeyIcons.icon("qr-code", 14)} Cobrar a seleccionado
          </button>
        </div>
      </div>

      <!-- Top Directory + Segmented Insights (Dribbble Manage Clients Architecture) -->
      <div class="grid grid-12" style="margin-bottom:20px;">
        <section class="card card--elevated span-8">
          <div class="filters-bar" style="margin-bottom:14px;">
            <div class="segmented" role="tablist" aria-label="Segmentar clientes" style="flex-wrap:wrap;">
              <button type="button" class="segmented-btn ${state.customerSegment === "ALL" ? "is-active" : ""}" data-cust-seg="ALL">Todos (${allClients.length})</button>
              <button type="button" class="segmented-btn ${state.customerSegment === "VIP" ? "is-active" : ""}" data-cust-seg="VIP">VIP</button>
              <button type="button" class="segmented-btn ${state.customerSegment === "COUPONS" ? "is-active" : ""}" data-cust-seg="COUPONS">Con cupones (${withCouponsCount})</button>
              <button type="button" class="segmented-btn ${state.customerSegment === "RECURRENT" ? "is-active" : ""}" data-cust-seg="RECURRENT">Recurrentes</button>
              <button type="button" class="segmented-btn ${state.customerSegment === "NEW" ? "is-active" : ""}" data-cust-seg="NEW">Nuevos</button>
            </div>

            <div style="display:flex;gap:8px;align-items:center;flex:1;min-width:210px;justify-content:flex-end;">
              <div class="input-icon-wrap" style="flex:1;max-width:240px;">
                <span class="input-icon">${PeyIcons.icon("search", 15)}</span>
                <input id="crmPhoneInput" class="input" type="search" value="${PeyUI.escapeHtml(state.customerSearch)}" placeholder="Nombre o 10 dígitos..." />
              </div>
              <button type="button" class="btn btn-primary btn-sm" id="btnSearchClient">Buscar</button>
            </div>
          </div>

          <div id="crmDirectoryRegion">${buildCrmDirectoryHtml(state)}</div>
        </section>

        <!-- Right Column: Segmented Bar Insights -->
        <div class="span-4" style="display:flex;flex-direction:column;gap:16px;">
          <section class="card card--obsidian">
            <div class="card-header" style="margin-bottom:12px;">
              <div>
                <h3 class="card-title">Actividad del directorio</h3>
                <p class="card-subtitle">Clientes con compras CoDi vs nuevos registros</p>
              </div>
              <span class="badge badge-turquoise tabular-nums">${activeSharePct}%</span>
            </div>
            <div class="crm-segmented-bar" style="margin-bottom:12px;">
              <div class="crm-seg-fill" style="width:${Math.max(8, activeSharePct)}%;background:linear-gradient(90deg,var(--electric-blue),var(--turquoise));"></div>
              <div class="crm-hatched-rest"></div>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:12.5px;">
              <div>
                <strong class="tabular-nums" style="font-size:1.15rem;color:var(--text-primary);">${activeCount}</strong>
                <div style="color:var(--text-muted);">Con pagos confirmados</div>
              </div>
              <div style="text-align:right;">
                <strong class="tabular-nums" style="font-size:1.15rem;color:var(--coral);">${withCouponsCount}</strong>
                <div style="color:var(--text-muted);">Con cupones activos</div>
              </div>
            </div>
          </section>

          <section class="card card--obsidian">
            <div class="card-header" style="margin-bottom:12px;">
              <div>
                <h3 class="card-title">Distribución por nivel</h3>
                <p class="card-subtitle">Niveles VIP calculados por el motor</p>
              </div>
            </div>
            <div class="crm-segmented-bar" style="margin-bottom:14px;">
              ${
                bronceCount > 0
                  ? `<div class="crm-seg-fill" style="width:${Math.max(12, Math.round((bronceCount / totalCount) * 100))}%;background:linear-gradient(90deg,var(--violet),var(--coral));" title="Bronce"></div>`
                  : ""
              }
              ${
                plataCount > 0
                  ? `<div class="crm-seg-fill" style="width:${Math.max(12, Math.round((plataCount / totalCount) * 100))}%;background:linear-gradient(90deg,var(--electric-blue),var(--cyan-400));" title="Plata"></div>`
                  : ""
              }
              ${
                oroCount > 0
                  ? `<div class="crm-seg-fill" style="width:${Math.max(12, Math.round((oroCount / totalCount) * 100))}%;background:linear-gradient(90deg,var(--turquoise),var(--mint));" title="Oro"></div>`
                  : ""
              }
              ${allClients.length === 0 ? `<div class="crm-hatched-rest"></div>` : ""}
            </div>
            <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center;">
              <div style="padding:8px;border-radius:10px;background:rgba(24, 18, 43,0.75);border:1px solid var(--border-subtle);">
                <div class="tabular-nums" style="font-weight:800;font-size:15px;color:var(--coral);">${bronceCount}</div>
                <div style="font-size:11px;color:var(--text-muted);">Bronce</div>
              </div>
              <div style="padding:8px;border-radius:10px;background:rgba(24, 18, 43,0.75);border:1px solid var(--border-subtle);">
                <div class="tabular-nums" style="font-weight:800;font-size:15px;color:var(--turquoise);">${plataCount}</div>
                <div style="font-size:11px;color:var(--text-muted);">Plata</div>
              </div>
              <div style="padding:8px;border-radius:10px;background:rgba(24, 18, 43,0.75);border:1px solid var(--border-subtle);">
                <div class="tabular-nums" style="font-weight:800;font-size:15px;color:var(--mint);">${oroCount}</div>
                <div style="font-size:11px;color:var(--text-muted);">Oro</div>
              </div>
            </div>
          </section>
        </div>
      </div>

      <!-- Selected Customer Individual Dossier -->
      ${
        state.clientLoading
          ? `<div class="grid grid-3">${PeyUI.skeletonCards(3)}</div>`
          : state.clientError
            ? `<section class="card">${PeyUI.emptyState({
                icon: "users",
                title: "Cliente no encontrado",
                desc: state.clientError,
              })}</section>`
            : c
              ? `
        <div class="grid grid-12">
          <div class="span-6" style="display:flex;flex-direction:column;gap:18px;">
            <section class="card card--elevated">
              <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:12px;">
                <div style="display:flex;align-items:center;gap:12px;">
                  <div class="crm-avatar-ring" style="width:50px;height:50px;">
                    <div class="crm-avatar-inner" style="font-size:1rem;">${PeyUI.escapeHtml((c.nombre || "C").charAt(0).toUpperCase())}</div>
                  </div>
                  <div>
                    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:4px;">
                      <span class="badge badge-turquoise">${PeyUI.escapeHtml(PeyUI.modeLabel(c.modo_actual))}</span>
                      <span class="badge badge-neutral">${PeyUI.escapeHtml(c.estado_cliente || "Activo")}</span>
                    </div>
                    <h3 style="font-size:1.3rem;font-weight:800;color:var(--text-primary);line-height:1.15;">${PeyUI.escapeHtml(c.nombre)}</h3>
                    <div class="mono" style="font-size:12.5px;color:var(--text-muted);margin-top:2px;">${PeyUI.escapeHtml(c.telefono)}</div>
                  </div>
                </div>
                ${PeyUI.vipBadge(c.progreso.nivel_vip)}
              </div>

              <div class="grid grid-3--compact" style="gap:10px;margin-top:16px;">
                <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:11px;border-radius:12px;">
                  <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Total compras</div>
                  <div class="tabular-nums" style="font-size:16px;font-weight:800;color:var(--text-primary);margin-top:3px;">${c.total_compras}</div>
                </div>
                <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:11px;border-radius:12px;">
                  <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Importe acum.</div>
                  <div class="tabular-nums" style="font-size:16px;font-weight:800;color:var(--mint);margin-top:3px;">${PeyUI.formatMXN(c.importe_acumulado_real)}</div>
                </div>
                <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:11px;border-radius:12px;">
                  <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Frecuencia</div>
                  <div class="tabular-nums" style="font-size:15px;font-weight:700;color:var(--turquoise);margin-top:3px;">${c.frecuencia_visitas_dias != null ? `c/${c.frecuencia_visitas_dias}d` : "—"}</div>
                </div>
                <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:11px;border-radius:12px;">
                  <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Puntos</div>
                  <div class="tabular-nums" style="font-size:15px;font-weight:700;color:var(--cyan-300);margin-top:3px;">${Number(c.progreso.puntos_saldo).toFixed(2)}</div>
                </div>
                <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:11px;border-radius:12px;">
                  <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Sellos</div>
                  <div class="tabular-nums" style="font-size:15px;font-weight:700;color:var(--turquoise);margin-top:3px;">${c.progreso.visitas_acumuladas}/${c.progreso.visitas_meta}</div>
                </div>
                <div style="background:rgba(15, 11, 26,0.85);border:1px solid var(--border-subtle);padding:11px;border-radius:12px;">
                  <div style="font-size:11px;color:var(--text-muted);font-weight:600;">Registro</div>
                  <div style="font-size:12.5px;font-weight:600;color:var(--text-secondary);margin-top:5px;">${c.creado_en ? new Date(c.creado_en).toLocaleDateString("es-MX", { day: "numeric", month: "short", year: "2-digit" }) : "—"}</div>
                </div>
              </div>

              <div style="margin-top:16px;padding-top:14px;border-top:1px solid var(--border-subtle);">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                  <span style="font-size:13px;font-weight:600;color:var(--text-primary);">Progreso hacia siguiente recompensa</span>
                  <strong class="tabular-nums" style="font-size:13px;color:var(--turquoise);">${prog.headline}</strong>
                </div>
                <div class="progress-track">
                  <div class="progress-fill" style="width:${prog.pct}%;"></div>
                </div>
                <div style="display:flex;justify-content:space-between;gap:8px;margin-top:7px;font-size:12px;color:var(--text-muted);flex-wrap:wrap;">
                  <span>${PeyUI.escapeHtml(prog.sub)}</span>
                  <span>Última actividad: ${PeyUI.formatDateTime(c.ultima_actividad)}</span>
                </div>
              </div>
            </section>

            <section class="card card--obsidian">
              <div class="card-header">
                <div>
                  <h3 class="card-title">Recompensas disponibles</h3>
                  <p class="card-subtitle">Valida y canjea recompensas en mostrador</p>
                </div>
                <span class="badge badge-coral">${c.cupones_activos.length} activo(s)</span>
              </div>
              ${
                c.cupones_activos.length
                  ? `<div style="display:flex;flex-direction:column;gap:10px;">
                      ${c.cupones_activos
                        .map(
                          (cp) => `
                        <div class="coupon-card">
                          <div>
                            <div class="mono" style="font-weight:700;color:var(--lavender);font-size:14px;">${PeyUI.escapeHtml(cp.codigo_cupon)}</div>
                            <div style="font-size:13px;color:var(--text-primary);margin-top:2px;">${PeyUI.escapeHtml(cp.descripcion)}</div>
                            ${cp.expira_en ? `<div style="font-size:11.5px;color:var(--text-muted);margin-top:2px;">Vigencia hasta: ${PeyUI.formatDateTime(cp.expira_en)}</div>` : ""}
                          </div>
                          <button type="button" class="btn btn-coral btn-sm" data-redeem-coupon="${PeyUI.escapeHtml(cp.codigo_cupon)}" data-redeem-desc="${PeyUI.escapeHtml(cp.descripcion)}">
                            ${PeyIcons.icon("gift", 14)} Canjear
                          </button>
                        </div>`
                        )
                        .join("")}
                    </div>`
                  : PeyUI.emptyState({
                      icon: "gift",
                      title: "Sin cupones pendientes",
                      desc: "Cuando el cliente alcance su meta, sus cupones aparecerán listos para canje aquí.",
                    })
              }
            </section>
          </div>

          <section class="card card--obsidian span-6">
            <div class="card-header">
              <div>
                <h3 class="card-title">Actividad cronológica y beneficios</h3>
                <p class="card-subtitle">Pagos CoDi confirmados e historial individual</p>
              </div>
              <button type="button" class="btn btn-secondary btn-sm" id="btnOpenWalletForClient">
                ${PeyIcons.icon("wallet", 14)} Tarjeta digital
              </button>
            </div>
            ${
              c.historial_reciente.length
                ? `<div class="table-wrap">
                    <table class="data-table data-table--compact">
                      <thead>
                        <tr>
                          <th>Referencia</th>
                          <th>Beneficio</th>
                          <th>Fecha</th>
                          <th class="num">Ahorro</th>
                          <th class="num">Importe</th>
                        </tr>
                      </thead>
                      <tbody>
                        ${c.historial_reciente
                          .map(
                            (h) => `
                          <tr>
                            <td class="mono" style="font-size:11.5px;">${PeyUI.escapeHtml(h.num_ref)}</td>
                            <td style="font-size:12.5px;color:var(--text-secondary);">${PeyUI.escapeHtml(h.beneficio_otorgado || "Pago confirmado")}</td>
                            <td style="font-size:12px;color:var(--text-muted);white-space:nowrap;">${PeyUI.formatDateTime(h.date_paid)}</td>
                            <td class="num tabular-nums" style="color:var(--mint);font-weight:600;">${h.ahorro_comision_mxn != null ? PeyUI.formatMXN(h.ahorro_comision_mxn) : "—"}</td>
                            <td class="num tabular-nums"><strong style="color:var(--text-primary);">${PeyUI.formatMXN(h.monto_mxn)}</strong></td>
                          </tr>`
                          )
                          .join("")}
                      </tbody>
                    </table>
                  </div>`
                : PeyUI.emptyState({
                    icon: "clock",
                    title: "Sin compras confirmadas aún",
                    desc: "Este cliente aún no tiene pagos confirmados registrados en su historial.",
                  })
            }
          </section>
        </div>
        `
              : ""
      }
      ${
        (state.empresasAfiliadas || []).length || PeyAPI.getAuthUser?.()?.rol === "ADMIN"
          ? `
        <section class="card card--elevated" style="margin-top:18px;">
          <div class="card-header">
            <div>
              <h3 class="card-title">Alianzas y Recompensas Afiliadas (CRM)</h3>
              <p class="card-subtitle">Emite cupones de empresas afiliadas para el cliente seleccionado según su nivel VIP y puntos.</p>
            </div>
            ${
              PeyAPI.getAuthUser?.()?.rol === "ADMIN"
                ? `<button type="button" class="btn btn-secondary btn-sm" id="btnAddAffiliate">+ Nueva alianza</button>`
                : ""
            }
          </div>
          ${
            (state.empresasAfiliadas || []).length
              ? `<div class="grid grid-3" style="gap:12px;">
                  ${(state.empresasAfiliadas || [])
                    .map(
                      (emp) => `
                    <div class="card card--obsidian" style="padding:14px;display:flex;flex-direction:column;gap:8px;">
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                        <strong style="color:var(--text-primary);font-size:14px;">${PeyUI.escapeHtml(emp.nombre)}</strong>
                        ${emp.giro ? `<span class="badge badge-neutral">${PeyUI.escapeHtml(emp.giro)}</span>` : ""}
                      </div>
                      <p style="font-size:12px;color:var(--text-muted);margin:0;">${PeyUI.escapeHtml(emp.descripcion)}</p>
                      ${
                        (emp.recompensas || []).length
                          ? (emp.recompensas || [])
                              .map(
                                (rec) => `
                              <div style="border-top:1px solid var(--border-subtle);padding-top:8px;display:flex;justify-content:space-between;align-items:center;gap:8px;">
                                <div>
                                  <div style="font-size:12.5px;font-weight:600;color:var(--text-primary);">${PeyUI.escapeHtml(rec.titulo)}</div>
                                  <div style="font-size:11px;color:var(--text-muted);">Min. ${PeyUI.escapeHtml(rec.nivel_minimo)} · ${Number(rec.puntos_costo || 0).toFixed(0)} pts</div>
                                </div>
                                <button type="button" class="btn btn-primary btn-sm" data-emit-affiliate="${rec.id}" ${!state.selectedPhone ? "disabled" : ""}>Emitir</button>
                              </div>`
                              )
                              .join("")
                          : `<div style="font-size:11.5px;color:var(--text-muted);">Sin recompensas registradas</div>`
                      }
                    </div>`
                    )
                    .join("")}
                </div>`
              : `<p style="font-size:13px;color:var(--text-muted);margin:0;">Aún no hay empresas afiliadas activas.</p>`
          }
        </section>`
          : ""
      }
    `;

    const bindDirectorySelection = () => {
      container.querySelectorAll("[data-select-phone]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const tel = btn.dataset.selectPhone;
          state.selectedPhone = tel;
          global.PeyApp.loadClient(tel);
        });
      });
    };

    bindDirectorySelection();

    const dirEl = container.querySelector("#crmDirectoryRegion");
    container.querySelectorAll("[data-cust-seg]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.customerSegment = btn.dataset.custSeg;
        PeyState.notify("crm-seg");
      });
    });

    const handleSearchInput = () => {
      const val = container.querySelector("#crmPhoneInput")?.value || "";
      state.customerSearch = val;
      if (dirEl) {
        dirEl.innerHTML = buildCrmDirectoryHtml(state);
        bindDirectorySelection();
      }
    };

    container.querySelector("#crmPhoneInput")?.addEventListener("input", handleSearchInput);
    container.querySelector("#crmPhoneInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") container.querySelector("#btnSearchClient")?.click();
    });

    container.querySelector("#btnSearchClient")?.addEventListener("click", () => {
      const raw = container.querySelector("#crmPhoneInput")?.value || "";
      const digits = PeyUI.normalizePhone(raw);
      if (digits.length === 10) {
        state.selectedPhone = digits;
        global.PeyApp.loadClient(digits);
      } else {
        handleSearchInput();
      }
    });

    container.querySelector("#btnRefreshClientes")?.addEventListener("click", async () => {
      await global.PeyApp.refreshClientes();
      if (state.selectedPhone) await global.PeyApp.loadClient(state.selectedPhone);
    });

    container.querySelector("#btnChargeSelectedClient")?.addEventListener("click", () => {
      state.chargeTelefono = state.selectedPhone;
      if (c?.nombre) state.chargeNombre = c.nombre;
      global.PeyApp.navigate("charge");
    });

    container.querySelector("#btnOpenWalletForClient")?.addEventListener("click", () => {
      global.PeyApp.navigate("wallet");
    });

    container.querySelectorAll("[data-emit-affiliate]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!state.selectedPhone) return;
        try {
          const res = await PeyAPI.emitirRecompensaAfiliada(btn.dataset.emitAffiliate, state.selectedPhone);
          PeyUI.showToast({
            title: "Cupón afiliado emitido",
            message: `${res.codigo_cupon} (${res.empresa_nombre})`,
            type: "success",
          });
          await global.PeyApp.loadClient(state.selectedPhone);
          await global.PeyApp.refreshClientes();
        } catch (err) {
          PeyUI.showToast({ title: "No se pudo emitir", message: err.message, type: "error" });
        }
      });
    });

    container.querySelector("#btnAddAffiliate")?.addEventListener("click", () => {
      const modal = PeyUI.openModal({
        title: "Registrar empresa afiliada y recompensa",
        bodyHtml: `
          <div style="display:flex;flex-direction:column;gap:10px;">
            <div class="field"><label class="field-label">Nombre empresa</label><input id="afNombre" class="input" placeholder="Ej. Panadería Sol" /></div>
            <div class="field"><label class="field-label">Descripción</label><input id="afDesc" class="input" placeholder="Descuentos exclusivos para clientes PeyPoints" /></div>
            <div class="field"><label class="field-label">Título recompensa</label><input id="afRecTitulo" class="input" placeholder="Ej. 15% de descuento" /></div>
            <div class="grid grid-2" style="gap:8px;">
              <div class="field"><label class="field-label">Nivel mínimo</label><select id="afNivel" class="select"><option value="BRONCE">BRONCE</option><option value="PLATA">PLATA</option><option value="ORO">ORO</option></select></div>
              <div class="field"><label class="field-label">Costo en puntos</label><input id="afCosto" class="input" type="number" min="0" step="1" value="10" /></div>
            </div>
          </div>`,
        footerHtml: `<button type="button" class="btn btn-secondary" id="afCancel">Cancelar</button><button type="button" class="btn btn-primary" id="afSave">Guardar alianza</button>`,
      });
      modal.root.querySelector("#afCancel").addEventListener("click", () => modal.close());
      modal.root.querySelector("#afSave").addEventListener("click", async () => {
        try {
          const emp = await PeyAPI.createEmpresaAfiliada({
            nombre: modal.root.querySelector("#afNombre").value.trim(),
            descripcion: modal.root.querySelector("#afDesc").value.trim(),
          });
          const recTitulo = modal.root.querySelector("#afRecTitulo").value.trim();
          if (recTitulo) {
            await PeyAPI.createRecompensaAfiliada({
              empresa_id: emp.id,
              titulo: recTitulo,
              descripcion: recTitulo,
              nivel_minimo: modal.root.querySelector("#afNivel").value,
              puntos_costo: Number(modal.root.querySelector("#afCosto").value || 0),
            });
          }
          modal.close();
          state.empresasAfiliadas = await PeyAPI.getEmpresasAfiliadas().catch(() => []);
          PeyState.notify("affiliates-updated");
          PeyUI.showToast({ title: "Alianza creada", message: emp.nombre, type: "success" });
        } catch (err) {
          PeyUI.showToast({ title: "Error al crear alianza", message: err.message, type: "error" });
        }
      });
    });

    container.querySelectorAll("[data-redeem-coupon]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const code = btn.dataset.redeemCoupon;
        const desc = btn.dataset.redeemDesc;
        const ok = await PeyUI.confirmDialog({
          title: "Confirmar canje de cupón",
          message: `¿Validar en mostrador el cupón ${code} (${desc})? Esta acción lo marcará como canjeado permanentemente.`,
          confirmLabel: "Canjear ahora",
          confirmClass: "btn-coral",
        });
        if (ok) {
          await global.PeyApp.redeemCoupon(code);
        }
      });
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.customers = renderCustomers;
})(window);
