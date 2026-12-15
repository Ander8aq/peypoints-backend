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
              <button type="button" class="btn btn-secondary" id="btnAuthLogout">
                Cerrar sesión
              </button>
            </div>
          </div>
        </section>

        ${
          authUser?.rol === "ADMIN"
            ? `
        <section class="card card--elevated span-6">
          <div class="card-header">
            <div>
              <h3 class="card-title">Catálogo de Productos y Servicios</h3>
              <p class="card-subtitle">Administra el catálogo SQL usado en la terminal POS.</p>
            </div>
            <span class="badge badge-turquoise">${(state.productos || []).length} activo(s)</span>
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;margin-bottom:14px;max-height:200px;overflow-y:auto;">
            ${(state.productos || [])
              .map(
                (p) => `
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 10px;border:1px solid var(--border-subtle);border-radius:10px;">
                <div>
                  <strong style="color:var(--text-primary);font-size:13px;">${PeyUI.escapeHtml(p.nombre)}</strong>
                  <div class="mono" style="font-size:11px;color:var(--text-muted);">${PeyUI.escapeHtml(p.id)} · ${PeyUI.formatMXN(p.precio_mxn)}</div>
                </div>
                <button type="button" class="btn btn-tertiary btn-sm" data-del-prod="${PeyUI.escapeHtml(p.id)}">Desactivar</button>
              </div>`
              )
              .join("")}
          </div>
          <div class="grid grid-2" style="gap:8px;margin-bottom:10px;">
            <input id="newProdCodigo" class="input mono" placeholder="Código (ej. prod-mocha)" />
            <input id="newProdNombre" class="input" placeholder="Nombre del producto" />
            <input id="newProdPrecio" class="input" type="number" step="0.01" min="0.01" placeholder="Precio MXN" />
            <input id="newProdDesc" class="input" placeholder="Descripción breve" />
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="btnCreateProd">+ Agregar producto</button>
        </section>

        <section class="card card--obsidian span-6">
          <div class="card-header">
            <div>
              <h3 class="card-title">Usuarios y Cajeros (RBAC)</h3>
              <p class="card-subtitle">Crea cuentas ADMIN, CAJERO o CLIENTE (con vinculación verificada de teléfono).</p>
            </div>
            <button type="button" class="btn btn-secondary btn-sm" id="btnLoadUsers">Cargar lista</button>
          </div>
          <div id="settingsUsersList" style="display:flex;flex-direction:column;gap:6px;margin-bottom:14px;font-size:12.5px;color:var(--text-muted);">
            Pulsa "Cargar lista" para consultar los usuarios registrados.
          </div>
          <div class="grid grid-2" style="gap:8px;margin-bottom:10px;">
            <input id="newUsrUsername" class="input" placeholder="usuario" />
            <input id="newUsrNombre" class="input" placeholder="Nombre completo" />
            <input id="newUsrPass" class="input" type="password" placeholder="Contraseña (mín. 8)" />
            <select id="newUsrRol" class="select">
              <option value="CAJERO">CAJERO</option>
              <option value="CLIENTE">CLIENTE</option>
              <option value="ADMIN">ADMIN</option>
            </select>
            <input id="newUsrTel" class="input mono" placeholder="Teléfono 10 dígitos (opcional)" style="grid-column:span 2;" />
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="btnCreateUser">+ Crear usuario</button>
        </section>`
            : ""
        }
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

    container.querySelector("#btnAuthLogout")?.addEventListener("click", () => {
      PeyAPI.logout();
    });

    container.querySelectorAll("[data-del-prod]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await PeyAPI.deleteProducto(btn.dataset.delProd);
          state.productos = await PeyAPI.getProductos();
          PeyState.notify("products-updated");
          PeyUI.showToast({ title: "Producto desactivado", message: btn.dataset.delProd, type: "info" });
        } catch (err) {
          PeyUI.showToast({ title: "Error", message: err.message, type: "error" });
        }
      });
    });

    container.querySelector("#btnCreateProd")?.addEventListener("click", async () => {
      try {
        await PeyAPI.createProducto({
          codigo: container.querySelector("#newProdCodigo").value.trim(),
          nombre: container.querySelector("#newProdNombre").value.trim(),
          precio_mxn: Number(container.querySelector("#newProdPrecio").value),
          descripcion: container.querySelector("#newProdDesc").value.trim(),
          tipo: "PRODUCTO",
        });
        state.productos = await PeyAPI.getProductos();
        PeyState.notify("products-updated");
        PeyUI.showToast({ title: "Producto agregado", message: "Catálogo actualizado.", type: "success" });
      } catch (err) {
        PeyUI.showToast({ title: "Error al crear producto", message: err.message, type: "error" });
      }
    });

    container.querySelector("#btnLoadUsers")?.addEventListener("click", async () => {
      const box = container.querySelector("#settingsUsersList");
      if (!box) return;
      try {
        const list = await PeyAPI.getUsuarios();
        box.innerHTML = list
          .map(
            (u) =>
              `<div style="display:flex;justify-content:space-between;padding:6px 8px;border:1px solid var(--border-subtle);border-radius:8px;">
                <span><strong style="color:var(--text-primary);">${PeyUI.escapeHtml(u.username)}</strong> (${PeyUI.escapeHtml(u.nombre)})</span>
                <span class="badge badge-neutral">${PeyUI.escapeHtml(u.rol)}</span>
              </div>`
          )
          .join("");
      } catch (err) {
        PeyUI.showToast({ title: "Error", message: err.message, type: "error" });
      }
    });

    container.querySelector("#btnCreateUser")?.addEventListener("click", async () => {
      try {
        const tel = container.querySelector("#newUsrTel").value.trim();
        await PeyAPI.createUsuario({
          username: container.querySelector("#newUsrUsername").value.trim(),
          nombre: container.querySelector("#newUsrNombre").value.trim(),
          password: container.querySelector("#newUsrPass").value,
          rol: container.querySelector("#newUsrRol").value,
          telefono: tel || null,
        });
        PeyUI.showToast({ title: "Usuario creado", message: "Cuenta registrada correctamente.", type: "success" });
        container.querySelector("#btnLoadUsers")?.click();
      } catch (err) {
        PeyUI.showToast({ title: "Error al crear usuario", message: err.message, type: "error" });
      }
    });
  }

  global.PeyViews = global.PeyViews || {};
  global.PeyViews.settings = renderSettings;
})(window);
