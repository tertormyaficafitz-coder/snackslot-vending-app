// =========================================================
// SnackSlot Vending — admin dashboard
// =========================================================
(function () {
  "use strict";

  const state = {
    activeTab: "orders",
    activeStatus: "all",
    orders: [],
    products: [],
    users: [],
    permissions: [],
    isSuperadmin: false,
    canManageUsers: false,
    currencySymbol: "$",
  };

  const els = {
    loginScreen: document.getElementById("loginScreen"),
    loginForm: document.getElementById("loginForm"),
    loginUsername: document.getElementById("loginUsername"),
    loginPassword: document.getElementById("loginPassword"),
    loginError: document.getElementById("loginError"),
    adminShell: document.getElementById("adminShell"),
    logoutBtn: document.getElementById("logoutBtn"),

    statsGrid: document.getElementById("statsGrid"),

    tabs: document.querySelectorAll(".admin-tab"),
    ordersTab: document.getElementById("ordersTab"),
    menuTab: document.getElementById("menuTab"),
    usersTab: document.getElementById("usersTab"),
    ordersPanel: document.getElementById("ordersPanel"),
    menuPanel: document.getElementById("menuPanel"),
    usersPanel: document.getElementById("usersPanel"),

    statusFilter: document.getElementById("statusFilter"),
    refreshOrdersBtn: document.getElementById("refreshOrdersBtn"),
    ordersList: document.getElementById("ordersList"),
    ordersEmptyState: document.getElementById("ordersEmptyState"),

    addProductBtn: document.getElementById("addProductBtn"),
    productsTableBody: document.getElementById("productsTableBody"),

    productModalOverlay: document.getElementById("productModalOverlay"),
    closeProductModalBtn: document.getElementById("closeProductModalBtn"),
    productForm: document.getElementById("productForm"),
    productModalTitle: document.getElementById("productModalTitle"),
    productFormError: document.getElementById("productFormError"),
    deleteProductBtn: document.getElementById("deleteProductBtn"),
    productImageFilename: document.getElementById("productImageFilename"),
    productImagePreview: document.getElementById("productImagePreview"),
    heroImageForm: document.getElementById("heroImageForm"),
    heroImageFile: document.getElementById("heroImageFile"),
    heroImagePreview: document.getElementById("heroImagePreview"),
    heroImageError: document.getElementById("heroImageError"),
    clearHeroImageBtn: document.getElementById("clearHeroImageBtn"),

    addUserBtn: document.getElementById("addUserBtn"),
    usersTableBody: document.getElementById("usersTableBody"),
    usersEmptyState: document.getElementById("usersEmptyState"),
    userEditor: document.getElementById("userEditor"),
    userEditorTitle: document.getElementById("userEditorTitle"),
    userForm: document.getElementById("userForm"),
    userFormError: document.getElementById("userFormError"),
    userId: document.getElementById("userId"),
    userUsername: document.getElementById("userUsername"),
    userPassword: document.getElementById("userPassword"),
    userPasswordHint: document.getElementById("userPasswordHint"),
    userActive: document.getElementById("userActive"),
    cancelUserEditBtn: document.getElementById("cancelUserEditBtn"),

    toast: document.getElementById("toast"),
  };

  function money(n) { return `${state.currencySymbol}${Number(n).toFixed(2)}`; }

  function showToast(message) {
    els.toast.textContent = message;
    els.toast.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => els.toast.classList.remove("show"), 2200);
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    if (res.status === 401) {
      showLogin();
      throw new Error("Session expired. Please log in again.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Something went wrong");
    return data;
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str ?? "";
    return div.innerHTML;
  }

  // ---------- Auth ----------

  function showLogin() {
    els.loginScreen.hidden = false;
    els.adminShell.hidden = true;
  }
  function showDashboard(auth) {
    state.isSuperadmin = Boolean(auth.is_superadmin);
    state.canManageUsers = state.isSuperadmin && auth.can_manage_users !== false;
    state.permissions = auth.permissions || [];
    els.loginScreen.hidden = true;
    els.adminShell.hidden = false;
    els.ordersTab.hidden = !state.isSuperadmin && !state.permissions.includes("orders");
    els.menuTab.hidden = !state.isSuperadmin && !state.permissions.includes("menu");
    els.usersTab.hidden = !state.canManageUsers;
    const firstTab = [...els.tabs].find((tab) => !tab.hidden);
    setActiveTab(firstTab ? firstTab.dataset.tab : "");
    loadEverything();
    if (auth.serverNeedsRestart) {
      showToast("Restart the server to enable staff account management.");
    }
  }

  function normalizeAuth(auth) {
    if (typeof auth.authenticated === "boolean") return auth;
    if (auth.is_admin) {
      return {
        authenticated: true,
        is_superadmin: true,
        permissions: ["orders", "menu"],
        can_manage_users: false,
        serverNeedsRestart: true,
      };
    }
    return { authenticated: false };
  }

  async function checkSession() {
    try {
      const auth = normalizeAuth(await api("/api/admin/session"));
      if (auth.authenticated) showDashboard(auth);
      else showLogin();
    } catch {
      showLogin();
    }
  }

  els.loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    els.loginError.hidden = true;
    try {
      await api("/api/admin/login", {
        method: "POST",
        body: JSON.stringify({
          username: els.loginUsername.value.trim(),
          password: els.loginPassword.value,
        }),
      });
      els.loginForm.reset();
      const auth = normalizeAuth(await api("/api/admin/session"));
      showDashboard(auth);
    } catch (err) {
      els.loginError.textContent = err.message;
      els.loginError.hidden = false;
    }
  });

  els.logoutBtn.addEventListener("click", async () => {
    await api("/api/admin/logout", { method: "POST" });
    showLogin();
  });

  // ---------- Tabs ----------

  function setActiveTab(tabName) {
    state.activeTab = tabName;
    els.tabs.forEach((tab) => {
      const active = tab.dataset.tab === tabName;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    els.ordersPanel.hidden = tabName !== "orders";
    els.menuPanel.hidden = tabName !== "menu";
    els.usersPanel.hidden = tabName !== "users";
  }

  els.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      if (!tab.hidden) setActiveTab(tab.dataset.tab);
    });
  });

  // ---------- Stats ----------

  async function loadStats() {
    if (!state.isSuperadmin && !state.permissions.includes("orders")) return;
    try {
      const stats = await api("/api/admin/stats");
      els.statsGrid.innerHTML = `
        <div class="stat-card">
          <div class="stat-label">Orders today</div>
          <div class="stat-value">${stats.orders_today}</div>
        </div>
        <div class="stat-card teal">
          <div class="stat-label">Revenue today</div>
          <div class="stat-value">${money(stats.revenue_today)}</div>
        </div>
        <div class="stat-card mango">
          <div class="stat-label">Pending / Preparing</div>
          <div class="stat-value">${stats.pending} / ${stats.preparing}</div>
        </div>
        <div class="stat-card lime">
          <div class="stat-label">Low stock items</div>
          <div class="stat-value">${stats.low_stock}</div>
        </div>`;
    } catch (err) {
      console.error(err);
    }
  }

  // ---------- Orders ----------

  els.statusFilter.querySelectorAll(".pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeStatus = btn.dataset.status;
      els.statusFilter.querySelectorAll(".pill").forEach((b) => b.classList.toggle("active", b === btn));
      loadOrders();
    });
  });
  els.refreshOrdersBtn.addEventListener("click", () => { loadOrders(); loadStats(); });

  async function loadOrders() {
    try {
      const query = state.activeStatus !== "all" ? `?status=${state.activeStatus}` : "";
      const { orders } = await api(`/api/admin/orders${query}`);
      state.orders = orders;
      renderOrders();
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderOrders() {
    els.ordersEmptyState.hidden = state.orders.length !== 0;
    els.ordersList.innerHTML = state.orders.map(orderCardHtml).join("");

    els.ordersList.querySelectorAll("[data-status-select]").forEach((select) => {
      select.addEventListener("change", async () => {
        const orderId = Number(select.dataset.statusSelect);
        try {
          await api(`/api/admin/orders/${orderId}/status`, {
            method: "PATCH",
            body: JSON.stringify({ status: select.value }),
          });
          showToast("Order status updated");
          loadStats();
          loadOrders();
        } catch (err) {
          showToast(err.message);
        }
      });
    });
  }

  function paymentBadgeHtml(o) {
    if (o.payment_method === "mpesa") {
      const label = o.payment_status === "paid" ? `Paid via M-Pesa${o.mpesa_receipt ? " · " + escapeHtml(o.mpesa_receipt) : ""}`
        : o.payment_status === "failed" ? "M-Pesa payment failed"
        : "Awaiting M-Pesa payment";
      const cls = o.payment_status === "paid" ? "available" : o.payment_status === "failed" ? "unavailable" : "low";
      return `<span class="badge ${cls}">${label}</span>`;
    }
    return `<span class="badge">Pay at pickup</span>`;
  }

  function orderCardHtml(o) {
    const itemsPreview = o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ");
    const statuses = ["pending", "preparing", "ready", "completed", "cancelled"];
    const contactLine = o.email
      ? `${escapeHtml(o.customer_name)} · ${escapeHtml(o.phone)} · ${escapeHtml(o.email)}`
      : `${escapeHtml(o.customer_name)} · ${escapeHtml(o.phone)}`;
    return `
      <div class="order-card">
        <div class="order-main">
          <span class="order-code">${o.order_code}</span>
          <span class="order-customer">${contactLine}</span>
          <span class="order-items-preview">${escapeHtml(itemsPreview)}</span>
          <span>${paymentBadgeHtml(o)}</span>
        </div>
        <div class="order-meta">
          <span class="order-total">${money(o.total)}</span>
          <span class="order-time">${new Date(o.created_at + "Z").toLocaleString()}</span>
          <select class="status-select" data-status-select="${o.id}">
            ${statuses.map((s) => `<option value="${s}" ${s === o.status ? "selected" : ""}>${s}</option>`).join("")}
          </select>
        </div>
      </div>`;
  }

  // ---------- Menu / products ----------

  async function loadProducts() {
    try {
      const { products } = await api("/api/products");
      state.products = products;
      renderProductsTable();
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderProductsTable() {
    els.productsTableBody.innerHTML = state.products
      .map((p) => {
        const stockBadge = p.stock <= 0
          ? `<span class="badge unavailable">Out</span>`
          : p.stock <= 5
          ? `<span class="badge low">${p.stock} left</span>`
          : p.stock;
        return `
        <tr>
          <td class="table-slot-code">${p.slot_code}</td>
          <td>${p.emoji} ${escapeHtml(p.name)}</td>
          <td>${escapeHtml(p.category)}</td>
          <td>${money(p.price)}</td>
          <td>${stockBadge}</td>
          <td><span class="badge ${p.is_available ? "available" : "unavailable"}">${p.is_available ? "Available" : "Hidden"}</span></td>
          <td><button class="table-edit-btn" data-edit="${p.id}">Edit</button></td>
        </tr>`;
      })
      .join("");

    els.productsTableBody.querySelectorAll("[data-edit]").forEach((btn) => {
      btn.addEventListener("click", () => openProductModal(Number(btn.dataset.edit)));
    });
  }

  async function loadProductImageOptions(selected) {
    try {
      const { images } = await api("/api/admin/product-images");
      els.productImageFilename.innerHTML =
        `<option value="">No photo — use emoji</option>` +
        images.map((f) => `<option value="${f}" ${f === selected ? "selected" : ""}>${f}</option>`).join("");
    } catch {
      els.productImageFilename.innerHTML = `<option value="">No photo — use emoji</option>`;
    }
    updateImagePreview();
  }

  function updateImagePreview() {
    const filename = els.productImageFilename.value;
    if (filename) {
      els.productImagePreview.src = `/static/product_images/${encodeURIComponent(filename)}`;
      els.productImagePreview.hidden = false;
    } else {
      els.productImagePreview.hidden = true;
    }
  }
  els.productImageFilename.addEventListener("change", updateImagePreview);

  async function loadHeroImage() {
    try {
      const config = await fetch("/api/config").then((response) => response.json());
      els.heroImagePreview.src = config.hero_image || "";
      els.heroImagePreview.hidden = !config.hero_image;
    } catch (err) {
      showToast("Couldn't load the current storefront background");
    }
  }

  els.heroImageForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    els.heroImageError.hidden = true;
    const image = els.heroImageFile.files[0];
    if (!image) {
      els.heroImageError.textContent = "Choose an image to upload";
      els.heroImageError.hidden = false;
      return;
    }

    const formData = new FormData();
    formData.append("image", image);
    try {
      const response = await fetch("/api/admin/hero-image", { method: "POST", body: formData });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Couldn't save the background image");
      els.heroImagePreview.src = `${data.hero_image}?v=${Date.now()}`;
      els.heroImagePreview.hidden = false;
      els.heroImageForm.reset();
      showToast("Storefront background updated");
    } catch (err) {
      els.heroImageError.textContent = err.message;
      els.heroImageError.hidden = false;
    }
  });

  els.clearHeroImageBtn.addEventListener("click", async () => {
    els.heroImageError.hidden = true;
    try {
      await api("/api/admin/hero-image", { method: "DELETE" });
      els.heroImagePreview.removeAttribute("src");
      els.heroImagePreview.hidden = true;
      els.heroImageForm.reset();
      showToast("Default storefront background restored");
    } catch (err) {
      els.heroImageError.textContent = err.message;
      els.heroImageError.hidden = false;
    }
  });

  function openProductModal(productId) {
    els.productFormError.hidden = true;
    els.productForm.reset();
    if (productId) {
      const p = state.products.find((x) => x.id === productId);
      els.productModalTitle.textContent = "Edit menu item";
      document.getElementById("productId").value = p.id;
      document.getElementById("productName").value = p.name;
      document.getElementById("productDescription").value = p.description || "";
      document.getElementById("productCategory").value = p.category;
      document.getElementById("productEmoji").value = p.emoji;
      document.getElementById("productPrice").value = p.price;
      document.getElementById("productStock").value = p.stock;
      document.getElementById("productAvailable").checked = !!p.is_available;
      els.deleteProductBtn.hidden = false;
      loadProductImageOptions(p.image_filename || "");
    } else {
      els.productModalTitle.textContent = "Add menu item";
      document.getElementById("productId").value = "";
      document.getElementById("productAvailable").checked = true;
      els.deleteProductBtn.hidden = true;
      loadProductImageOptions("");
    }
    els.productModalOverlay.hidden = false;
  }
  function closeProductModal() { els.productModalOverlay.hidden = true; }

  els.addProductBtn.addEventListener("click", () => openProductModal(null));
  els.closeProductModalBtn.addEventListener("click", closeProductModal);
  els.productModalOverlay.addEventListener("click", (e) => { if (e.target === els.productModalOverlay) closeProductModal(); });

  els.productForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    els.productFormError.hidden = true;

    const productId = document.getElementById("productId").value;
    const payload = {
      name: document.getElementById("productName").value.trim(),
      description: document.getElementById("productDescription").value.trim(),
      category: document.getElementById("productCategory").value.trim(),
      emoji: document.getElementById("productEmoji").value.trim() || "🍽️",
      image_filename: els.productImageFilename.value,
      price: parseFloat(document.getElementById("productPrice").value),
      stock: parseInt(document.getElementById("productStock").value, 10),
      is_available: document.getElementById("productAvailable").checked,
    };

    try {
      if (productId) {
        await api(`/api/admin/products/${productId}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Item updated");
      } else {
        await api("/api/admin/products", { method: "POST", body: JSON.stringify(payload) });
        showToast("Item added");
      }
      closeProductModal();
      loadProducts();
      loadStats();
    } catch (err) {
      els.productFormError.textContent = err.message;
      els.productFormError.hidden = false;
    }
  });

  els.deleteProductBtn.addEventListener("click", async () => {
    const productId = document.getElementById("productId").value;
    if (!productId) return;
    if (!confirm("Remove this item from the machine?")) return;
    try {
      await api(`/api/admin/products/${productId}`, { method: "DELETE" });
      showToast("Item removed");
      closeProductModal();
      loadProducts();
      loadStats();
    } catch (err) {
      showToast(err.message);
    }
  });

  // ---------- Staff users ----------

  async function loadUsers() {
    try {
      const { users } = await api("/api/admin/users");
      state.users = users;
      renderUsers();
    } catch (err) {
      showToast(err.message);
    }
  }

  function renderUsers() {
    els.usersEmptyState.hidden = state.users.length !== 0;
    els.usersTableBody.innerHTML = state.users.map((user) => {
      const accessLabels = user.permissions.map((permission) =>
        permission === "orders" ? "Orders" : "Menu items"
      ).join(", ");
      return `
        <tr>
          <td>${escapeHtml(user.username)}</td>
          <td>${escapeHtml(accessLabels)}</td>
          <td><span class="badge ${user.is_active ? "available" : "unavailable"}">${user.is_active ? "Active" : "Disabled"}</span></td>
          <td class="user-actions">
            <button class="table-edit-btn" data-user-edit="${user.id}" type="button">Edit</button>
            <button class="user-delete-btn" data-user-delete="${user.id}" type="button">Delete</button>
          </td>
        </tr>`;
    }).join("");

    els.usersTableBody.querySelectorAll("[data-user-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const user = state.users.find((item) => item.id === Number(button.dataset.userEdit));
        if (user) openUserEditor(user);
      });
    });
    els.usersTableBody.querySelectorAll("[data-user-delete]").forEach((button) => {
      button.addEventListener("click", async () => {
        const user = state.users.find((item) => item.id === Number(button.dataset.userDelete));
        if (!user || !confirm(`Delete the staff account "${user.username}"?`)) return;
        try {
          await api(`/api/admin/users/${user.id}`, { method: "DELETE" });
          showToast("Staff account deleted");
          loadUsers();
        } catch (err) {
          showToast(err.message);
        }
      });
    });
  }

  function openUserEditor(user) {
    els.userForm.reset();
    els.userFormError.hidden = true;
    els.userId.value = user ? user.id : "";
    els.userUsername.value = user ? user.username : "";
    els.userPassword.value = "";
    els.userPassword.required = !user;
    els.userPasswordHint.textContent = user ? "Leave blank to keep the current password" : "At least 10 characters";
    els.userActive.checked = user ? user.is_active : true;
    document.querySelectorAll('input[name="userPermission"]').forEach((checkbox) => {
      checkbox.checked = Boolean(user && user.permissions.includes(checkbox.value));
    });
    els.userEditorTitle.textContent = user ? "Edit staff user" : "Add staff user";
    els.userEditor.hidden = false;
    els.userUsername.focus();
  }

  function closeUserEditor() {
    els.userEditor.hidden = true;
    els.userForm.reset();
  }

  els.addUserBtn.addEventListener("click", () => openUserEditor(null));
  els.cancelUserEditBtn.addEventListener("click", closeUserEditor);
  els.userForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    els.userFormError.hidden = true;
    const userId = els.userId.value;
    const payload = {
      username: els.userUsername.value.trim(),
      password: els.userPassword.value,
      permissions: [...document.querySelectorAll('input[name="userPermission"]:checked')]
        .map((checkbox) => checkbox.value),
      is_active: els.userActive.checked,
    };

    try {
      await api(userId ? `/api/admin/users/${userId}` : "/api/admin/users", {
        method: userId ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
      closeUserEditor();
      showToast(userId ? "Staff account updated" : "Staff account created");
      loadUsers();
    } catch (err) {
      els.userFormError.textContent = err.message;
      els.userFormError.hidden = false;
    }
  });

  // ---------- Init ----------

  async function loadEverything() {
    await loadConfig();
    if (state.isSuperadmin || state.permissions.includes("orders")) {
      loadStats();
      loadOrders();
    }
    if (state.isSuperadmin || state.permissions.includes("menu")) {
      loadHeroImage();
      loadProducts();
    }
    if (state.canManageUsers) loadUsers();
  }

  async function loadConfig() {
    try {
      const config = await fetch("/api/config").then((r) => r.json());
      state.currencySymbol = config.currency_symbol || "$";
    } catch {
      // keep default symbol
    }
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeProductModal();
  });

  checkSession();
})();
