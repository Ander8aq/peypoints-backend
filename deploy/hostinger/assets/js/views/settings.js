/* ==========================================================================
   PeyPoints 2.0 — Configuración (Backend Connection & System Diagnostics)
   ========================================================================== */

(function (global) {
  function renderSettings(container, state) {
    const baseUrl = PeyAPI.getBaseUrl();
    const h = state.health;
    const authUser = PeyAPI.getAuthUser ? PeyAPI.getAuthUser() : null;

    container.innerHTML = `
      <div class="view-header">
        <div>
          <h2 class="view-title">Configuración</h2>
          <p class="view-desc">Conexión con el backend FastAPI, sesión JWT/RBAC, estado de Pey CoDi y documentación OpenAPI.</p>
        </div>
      </div>

      <div class="grid grid-12">
        <section class="card card--elevated span-6">
          <div class="card-header">
            <div>
              <h3 class="card-title">Conexión con API Backend</h3>
              <p class="card-subtitle">Configura el servidor local, túnel Cloudflare o dominio de producción.</p>
            </div>
            <span class="badge ${state.apiStatus === "ok" ? "badge-mint" : "badge-danger"}">
              <span class="badge-dot"></span>${state.apiStatus === "ok" ? "Conectado" : "Sin conexión"}
            </span>
          </div>

          <div class="field" style="margin-bottom:16px;">
            <label class="field-label" for="settingsBaseUrlInput">URL Base del Backend (HTTPS / HTTP)</label>
            <input id="settingsBaseUrlInput" class="input mono" type="url" value="${PeyUI.escapeHtml(baseUrl)}" placeholder="http://localhost:8000" />
          </div>

          <div style="display:flex;gap:10px;flex-wrap:wrap;">
            <button type="button" class="btn btn-primary" id="btnApplyBaseUrl">
              ${PeyIcons.icon("refresh", 15)} Conectar y refrescar
            </button>
            <button type="button" class="btn btn-secondary" id="btnResetBaseUrl">
              Restaurar URL detectada
            </button>
            <a class="btn btn-secondary" href="${PeyUI.escapeHtml(baseUrl)}/docs" target="_blank" rel="noopener">
              ${PeyIcons.icon("external-link", 15)} Swagger /docs
            </a>
          </div>
        </section>

        <section class="card card--obsidian span-6">
          <div class="card-header">
            <div>
              <h3 class="card-title">Diagnóstico del sistema</h3>
              <p class="card-subtitle">Respuesta en vivo de GET /health</p>
            </div>
          </div>

          <div style="display:flex;flex-direction:column;gap:10px;font-size:13px;">
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border-subtle);">
              <span style="color:var(--text-muted);">Servicio</span>
              <strong style="color:var(--text-primary);">${PeyUI.escapeHtml(h?.service || "—")}</strong>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border-subtle);">
              <span style="color:var(--text-muted);">Modo Pey (PEY_MODE)</span>
              <span class="badge badge-turquoise mono">${PeyUI.escapeHtml(h?.pey_mode || "—")}</span>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border-subtle);">
              <span style="color:var(--text-muted);">Base de datos</span>
              <strong class="mono" style="color:var(--text-primary);">${PeyUI.escapeHtml(h?.db_backend || "—")}</strong>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border-subtle);">
              <span style="color:var(--text-muted);">WebSocket</span>
              <strong style="color:var(--text-primary);">${PeyUI.escapeHtml(state.wsStatus)} (${h?.ws_connections ?? 0} activos)</strong>
            </div>
            <div style="display:flex;justify-content:space-between;padding:8px 0;">
              <span style="color:var(--text-muted);">Comercios configurados</span>
              <strong style="color:var(--text-primary);">${h?.negocios_configurados ?? "—"}</strong>
            </div>
          </div>
        </section>

        <section class="card card--elevated span-12">
          <div class="card-header">
            <div>
              <h3 class="card-title">Sesión JWT y Rol Activo (RBAC)</h3>
              <p class="card-subtitle">Autenticación Bearer contra POST /api/auth/login para operar cobros, CRM y WebSockets.</p>
            </div>
            <span class="badge ${authUser ? "badge-mint" : "badge-amber"}">
              <span class="badge-dot"></span>${authUser ? `${PeyUI.escapeHtml(authUser.username)} · ${PeyUI.escapeHtml(authUser.rol)}` : "Sin sesión"}
            </span>
          </div>

          <div class="grid grid-3" style="gap:12px;align-items:end;">
            <div class="field">
              <label class="field-label" for="settingsAuthUser">Usuario</label>
              <input id="settingsAuthUser" class="input" type="text" value="${PeyUI.escapeHtml(authUser?.username || "admin")}" placeholder="admin o cajero" />
            </div>
            <div class="field">
              <label class="field-label" for="settingsAuthPass">Contraseña</label>
              <input id="settingsAuthPass" class="input" type="password" value="" placeholder="••••••••" />
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" id="btnAuthLogin">
                ${PeyIcons.icon("shield-check", 15)} Iniciar sesión
              </button>
              <button type="button" class="btn btn-secondary" id="btnAuthRefresh">
                ${PeyIcons.icon("refresh", 15)} Renovar token
              </button>
            </div>
          </div>
        </section>
      </div>
    `;

    container.querySelector("#btnApplyBaseUrl")?.addEventListener("click", async () => {
      const val = container.querySelector("#settingsBaseUrlInput")?.value;
      PeyAPI.setBaseUrl(val);
      await global.PeyApp.bootstrap();
      PeyUI.showToast({ title: "Endpoint actualizado", message: PeyAPI.getBaseUrl(), type: "info" });
    });

    container.querySelector("#btnResetBaseUrl")?.addEventListener("click", async () => {
      const url = PeyAPI.resetBaseUrl();
      await global.PeyApp.bootstrap();
      PeyUI.showToast({ title: "URL restaurada", message: url, type: "info" });
    });

    container.querySelector("#btnAuthLogin")?.addEventListener("click", async () => {
      const u = container.querySelector("#settingsAuthUser")?.value?.trim();
      const p = container.querySelector("#settingsAuthPass")?.value || "";
      if (!u || !p) {
        PeyUI.showToast({ title: "Credenciales incompletas", message: "Ingresa usuario y contraseña.", type: "warn" });
        return;
      }
      try {
        const res = await PeyAPI.login(u, p);
        await global.PeyApp.bootstrap();
        PeyUI.showToast({
          title: "Sesión iniciada",
          message: `${res.usuario?.nombre || u} (${res.usuario?.rol || "OK"})`,
          type: "success",
        });
      } catch (err) {
        PeyUI.showToast({ title: "Error de acceso", message: err.message, type: "error" });
      }
    });

    container.querySelector("#btnAuthRefresh")?.addEventListener("click", async () => {
      await PeyAPI.ensureAuthenticated(true);
      await global.PeyApp.bootstrap();
      PeyUI.showToast({ title: "Token renovado", message: "Sesión JWT actualizada.", type: "info" });
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.settings = renderSettings;
})(window);
