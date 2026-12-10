// =========================================================
// SnackSlot Vending — customer frontend
// =========================================================
(function () {
  "use strict";

  const state = {
    products: [],
    categories: [],
    activeCategory: "All",
    cart: {}, // product_id -> { product, quantity }
    mpesaEnabled: false,
    currentOrderId: null,
    pollTimer: null,
    currencySymbol: "$",
  };

  const els = {
    year: document.getElementById("year"),
    hero: document.querySelector(".hero"),
    categoryPills: document.getElementById("categoryPills"),
    menuGrid: document.getElementById("menuGrid"),
    menuEmptyState: document.getElementById("menuEmptyState"),

    cartToggleBtn: document.getElementById("cartToggleBtn"),
    closeCartBtn: document.getElementById("closeCartBtn"),
    cartDrawer: document.getElementById("cartDrawer"),
    drawerOverlay: document.getElementById("drawerOverlay"),
    cartItems: document.getElementById("cartItems"),
    cartEmptyMsg: document.getElementById("cartEmptyMsg"),
    cartFooter: document.getElementById("cartFooter"),
    cartTotal: document.getElementById("cartTotal"),
    cartCount: document.getElementById("cartCount"),
    checkoutBtn: document.getElementById("checkoutBtn"),

    checkoutOverlay: document.getElementById("checkoutOverlay"),
    closeCheckoutBtn: document.getElementById("closeCheckoutBtn"),
    checkoutForm: document.getElementById("checkoutForm"),
    checkoutSummary: document.getElementById("checkoutSummary"),
    checkoutError: document.getElementById("checkoutError"),
    placeOrderBtn: document.getElementById("placeOrderBtn"),
    mpesaOption: document.getElementById("mpesaOption"),

    mpesaWaitOverlay: document.getElementById("mpesaWaitOverlay"),
    mpesaWaitPhone: document.getElementById("mpesaWaitPhone"),
    mpesaWaitStatus: document.getElementById("mpesaWaitStatus"),
    mpesaWaitCancelBtn: document.getElementById("mpesaWaitCancelBtn"),

    confirmOverlay: document.getElementById("confirmOverlay"),
    closeConfirmBtn: document.getElementById("closeConfirmBtn"),
    confirmCode: document.getElementById("confirmCode"),
    confirmDoneBtn: document.getElementById("confirmDoneBtn"),
    confirmPaymentNote: document.getElementById("confirmPaymentNote"),
    confirmBadge: document.getElementById("confirmBadge"),

    trackOrderBtn: document.getElementById("trackOrderBtn"),
    heroTrackBtn: document.getElementById("heroTrackBtn"),
    trackOverlay: document.getElementById("trackOverlay"),
    closeTrackBtn: document.getElementById("closeTrackBtn"),
    trackForm: document.getElementById("trackForm"),
    trackCodeInput: document.getElementById("trackCodeInput"),
    trackResult: document.getElementById("trackResult"),

    toast: document.getElementById("toast"),
  };

  // ---------- Utilities ----------

  function money(n) {
    return `${state.currencySymbol}${Number(n).toFixed(2)}`;
  }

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
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || "Something went wrong");
    }
    return data;
  }

  // ---------- Data loading ----------

  async function loadMenu() {
    try {
      const [{ products }, { categories }, config] = await Promise.all([
        api("/api/products"),
        api("/api/categories"),
        api("/api/config"),
      ]);
      state.products = products;
      state.categories = categories;
      state.mpesaEnabled = !!config.mpesa_enabled;
      state.currencySymbol = config.currency_symbol || "$";
      if (config.hero_image) {
        els.hero.style.setProperty("--hero-background-image", `url("${config.hero_image}")`);
      } else {
        els.hero.style.removeProperty("--hero-background-image");
      }
      els.mpesaOption.hidden = !state.mpesaEnabled;
      renderCategoryPills();
      renderMenu();
    } catch (err) {
      els.menuGrid.innerHTML = `<p class="empty-state">Couldn't load the menu right now. Please refresh.</p>`;
      console.error(err);
    }
  }

  // ---------- Rendering ----------

  function renderCategoryPills() {
    const cats = ["All", ...state.categories];
    els.categoryPills.innerHTML = cats
      .map(
        (c) =>
          `<button class="pill ${c === state.activeCategory ? "active" : ""}" data-category="${c}" role="tab" aria-selected="${c === state.activeCategory}">${c}</button>`
      )
      .join("");

    els.categoryPills.querySelectorAll(".pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeCategory = btn.dataset.category;
        renderCategoryPills();
        renderMenu();
      });
    });
  }

  function renderMenu() {
    const filtered =
      state.activeCategory === "All"
        ? state.products
        : state.products.filter((p) => p.category === state.activeCategory);

    els.menuEmptyState.hidden = filtered.length !== 0;
    els.menuGrid.innerHTML = filtered.map(productCardHtml).join("");

    els.menuGrid.querySelectorAll("[data-add]").forEach((btn) => {
      btn.addEventListener("click", () => addToCart(Number(btn.dataset.add)));
    });
    els.menuGrid.querySelectorAll("[data-inc]").forEach((btn) => {
      btn.addEventListener("click", () => changeQty(Number(btn.dataset.inc), 1));
    });
    els.menuGrid.querySelectorAll("[data-dec]").forEach((btn) => {
      btn.addEventListener("click", () => changeQty(Number(btn.dataset.dec), -1));
    });
  }

  function productCardHtml(p) {
    const inCart = state.cart[p.id];
    const soldOut = !p.is_available || p.stock <= 0;
    const lowStock = !soldOut && p.stock <= 5;

    let controlHtml;
    if (soldOut) {
      controlHtml = `<button class="add-btn" disabled aria-label="Sold out">—</button>`;
    } else if (inCart) {
      controlHtml = `
        <div class="qty-control">
          <button type="button" data-dec="${p.id}" aria-label="Remove one ${escapeHtml(p.name)}">−</button>
          <span>${inCart.quantity}</span>
          <button type="button" data-inc="${p.id}" aria-label="Add one more ${escapeHtml(p.name)}" ${inCart.quantity >= p.stock ? "disabled" : ""}>+</button>
        </div>`;
    } else {
      controlHtml = `<button class="add-btn" data-add="${p.id}" aria-label="Add ${escapeHtml(p.name)} to cart">+</button>`;
    }

    const visual = p.image_filename
      ? `<img src="/static/product_images/${encodeURIComponent(p.image_filename)}" alt="" loading="lazy" onerror="this.hidden=true; this.nextElementSibling.hidden=false;"><span class="product-emoji-fallback" hidden>${escapeHtml(p.emoji)}</span>`
      : `<span class="product-emoji-fallback">${escapeHtml(p.emoji)}</span>`;

    return `
      <article class="product-card">
        <span class="slot-badge">${p.slot_code}</span>
        <div class="product-visual" aria-hidden="true">${visual}</div>
        <h3 class="product-name">${escapeHtml(p.name)}</h3>
        <p class="product-desc">${escapeHtml(p.description || "")}</p>
        <div class="product-footer">
          <div>
            <div class="product-price">${money(p.price)}</div>
            <div class="stock-tag ${lowStock ? "low" : ""}">${soldOut ? "Sold out" : lowStock ? `Only ${p.stock} left` : "In stock"}</div>
          </div>
          ${controlHtml}
        </div>
      </article>`;
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  // ---------- Cart logic ----------

  function addToCart(productId) {
    const product = state.products.find((p) => p.id === productId);
    if (!product || product.stock <= 0) return;
    state.cart[productId] = { product, quantity: 1 };
    bumpCartCount();
    renderMenu();
    renderCart();
    showToast(`${product.name} added to cart`);
  }

  function changeQty(productId, delta) {
    const entry = state.cart[productId];
    if (!entry) return;
    const next = entry.quantity + delta;
    if (next <= 0) {
      delete state.cart[productId];
    } else if (next <= entry.product.stock) {
      entry.quantity = next;
    }
    bumpCartCount();
    renderMenu();
    renderCart();
  }

  function removeFromCart(productId) {
    delete state.cart[productId];
    bumpCartCount();
    renderMenu();
    renderCart();
  }

  function cartEntries() {
    return Object.values(state.cart);
  }

  function cartTotal() {
    return cartEntries().reduce((sum, e) => sum + e.product.price * e.quantity, 0);
  }

  function bumpCartCount() {
    const count = cartEntries().reduce((s, e) => s + e.quantity, 0);
    els.cartCount.textContent = count;
    els.cartCount.classList.remove("bump");
    void els.cartCount.offsetWidth;
    els.cartCount.classList.add("bump");
  }

  function renderCart() {
    const entries = cartEntries();
    els.cartEmptyMsg.hidden = entries.length !== 0;
    els.cartFooter.hidden = entries.length === 0;

    els.cartItems.innerHTML = entries
      .map(
        (e) => `
        <div class="cart-line">
          <div class="cart-line-emoji" aria-hidden="true">${e.product.emoji}</div>
          <div class="cart-line-info">
            <div class="cart-line-name">${escapeHtml(e.product.name)}</div>
            <div class="cart-line-price">${money(e.product.price)} × ${e.quantity} = ${money(e.product.price * e.quantity)}</div>
          </div>
          <div class="cart-line-actions">
            <button type="button" data-cart-dec="${e.product.id}" aria-label="Decrease quantity">−</button>
            <span>${e.quantity}</span>
            <button type="button" data-cart-inc="${e.product.id}" aria-label="Increase quantity">+</button>
          </div>
        </div>`
      )
      .join(entries.length ? "" : "") + (entries.length ? `<div style="text-align:right;margin-top:6px;">${entries.map(e => `<button type="button" class="remove-line-btn" data-cart-remove="${e.product.id}">remove ${escapeHtml(e.product.name)}</button>`).join("<br>")}</div>` : "");

    els.cartItems.querySelectorAll("[data-cart-inc]").forEach((b) =>
      b.addEventListener("click", () => changeQty(Number(b.dataset.cartInc), 1))
    );
    els.cartItems.querySelectorAll("[data-cart-dec]").forEach((b) =>
      b.addEventListener("click", () => changeQty(Number(b.dataset.cartDec), -1))
    );
    els.cartItems.querySelectorAll("[data-cart-remove]").forEach((b) =>
      b.addEventListener("click", () => removeFromCart(Number(b.dataset.cartRemove)))
    );

    els.cartTotal.textContent = money(cartTotal());
  }

  // ---------- Drawer / modal open-close ----------

  function openCart() {
    els.cartDrawer.classList.add("open");
    els.cartDrawer.setAttribute("aria-hidden", "false");
    els.drawerOverlay.hidden = false;
    els.cartToggleBtn.setAttribute("aria-expanded", "true");
  }
  function closeCart() {
    els.cartDrawer.classList.remove("open");
    els.cartDrawer.setAttribute("aria-hidden", "true");
    els.drawerOverlay.hidden = true;
    els.cartToggleBtn.setAttribute("aria-expanded", "false");
  }

  function openModal(overlay) { overlay.hidden = false; }
  function closeModal(overlay) { overlay.hidden = true; }

  // ---------- Checkout ----------

  function renderCheckoutSummary() {
    const entries = cartEntries();
    els.checkoutSummary.innerHTML =
      entries.map((e) => `<div class="modal-summary-row"><span>${e.quantity}× ${escapeHtml(e.product.name)}</span><span>${money(e.product.price * e.quantity)}</span></div>`).join("") +
      `<div class="modal-summary-total"><span>Total</span><span>${money(cartTotal())}</span></div>`;
  }

  async function handleCheckoutSubmit(evt) {
    evt.preventDefault();
    els.checkoutError.hidden = true;

    const entries = cartEntries();
    if (entries.length === 0) return;

    const paymentMethod = els.checkoutForm.querySelector('input[name="payment_method"]:checked').value;
    const phone = document.getElementById("customerPhone").value.trim();

    const payload = {
      customer_name: document.getElementById("customerName").value.trim(),
      phone,
      email: document.getElementById("customerEmail").value.trim(),
      notes: document.getElementById("orderNotes").value.trim(),
      items: entries.map((e) => ({ product_id: e.product.id, quantity: e.quantity })),
      payment_method: paymentMethod,
    };

    els.placeOrderBtn.disabled = true;
    els.placeOrderBtn.textContent = paymentMethod === "mpesa" ? "Sending M-Pesa prompt…" : "Placing order…";
    try {
      const res = await fetch("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (!res.ok && !data.order) {
        throw new Error(data.error || "Something went wrong");
      }

      const order = data.order;
      state.cart = {};
      bumpCartCount();
      renderCart();
      closeCart();
      closeModal(els.checkoutOverlay);
      els.checkoutForm.reset();
      await loadMenu(); // refresh stock

      if (data.mpesa_error) {
        // Order was created but the STK push failed to send — fall back gracefully.
        showConfirmation(order, `We couldn't send the M-Pesa prompt (${data.mpesa_error}). Your order is saved — please pay at pickup.`);
        return;
      }

      if (paymentMethod === "mpesa") {
        els.mpesaWaitPhone.textContent = phone;
        els.mpesaWaitStatus.textContent = "Waiting for confirmation…";
        openModal(els.mpesaWaitOverlay);
        pollPaymentStatus(order);
      } else {
        showConfirmation(order, "Show this code at the machine, or use it to track your order.");
      }
    } catch (err) {
      els.checkoutError.textContent = err.message;
      els.checkoutError.hidden = false;
    } finally {
      els.placeOrderBtn.disabled = false;
      els.placeOrderBtn.textContent = "Place order";
    }
  }

  function showConfirmation(order, note) {
    els.confirmCode.textContent = order.order_code;
    els.confirmPaymentNote.textContent = note;
    els.confirmBadge.textContent = "✅";
    openModal(els.confirmOverlay);
  }

  function pollPaymentStatus(order) {
    const startedAt = Date.now();
    const TIMEOUT_MS = 90 * 1000; // give up polling after 90s; customer can still pay at pickup

    clearInterval(state.pollTimer);
    state.pollTimer = setInterval(async () => {
      if (Date.now() - startedAt > TIMEOUT_MS) {
        clearInterval(state.pollTimer);
        closeModal(els.mpesaWaitOverlay);
        showConfirmation(order, "We didn't get payment confirmation in time. If M-Pesa deducted you, we'll match it shortly — otherwise pay at pickup.");
        return;
      }
      try {
        const status = await api(`/api/orders/${order.id}/payment-status`);
        if (status.payment_status === "paid") {
          clearInterval(state.pollTimer);
          closeModal(els.mpesaWaitOverlay);
          showConfirmation(order, `Payment received (M-Pesa ref ${status.mpesa_receipt || "—"}). Show this code at pickup.`);
        } else if (status.payment_status === "failed") {
          clearInterval(state.pollTimer);
          closeModal(els.mpesaWaitOverlay);
          showConfirmation(order, "M-Pesa payment wasn't completed. Your order is still saved — you can pay at pickup instead.");
        } else {
          els.mpesaWaitStatus.textContent = "Waiting for confirmation…";
        }
      } catch {
        // transient network error — keep polling silently
      }
    }, 3000);
  }

  // ---------- Track order ----------

  async function handleTrackSubmit(evt) {
    evt.preventDefault();
    const code = els.trackCodeInput.value.trim().toUpperCase();
    if (!code) return;
    els.trackResult.innerHTML = `<p>Looking up your order…</p>`;
    try {
      const { order } = await api(`/api/orders/track/${encodeURIComponent(code)}`);
      els.trackResult.innerHTML = `
        <div class="track-status-card">
          <p><strong>${order.order_code}</strong></p>
          <p style="margin:8px 0;"><span class="status-pill ${order.status}">${order.status}</span></p>
          <p>Total: ${money(order.total)}</p>
          <p style="margin-top:8px;color:var(--gray-600);font-size:0.85rem;">Placed ${new Date(order.created_at + "Z").toLocaleString()}</p>
        </div>`;
    } catch (err) {
      els.trackResult.innerHTML = `<p class="form-error">${err.message}</p>`;
    }
  }

  // ---------- Wiring ----------

  function init() {
    els.year.textContent = new Date().getFullYear();

    els.cartToggleBtn.addEventListener("click", openCart);
    els.closeCartBtn.addEventListener("click", closeCart);
    els.drawerOverlay.addEventListener("click", closeCart);

    els.checkoutBtn.addEventListener("click", () => {
      if (cartEntries().length === 0) return;
      renderCheckoutSummary();
      openModal(els.checkoutOverlay);
    });
    els.closeCheckoutBtn.addEventListener("click", () => closeModal(els.checkoutOverlay));
    els.checkoutOverlay.addEventListener("click", (e) => { if (e.target === els.checkoutOverlay) closeModal(els.checkoutOverlay); });
    els.checkoutForm.addEventListener("submit", handleCheckoutSubmit);

    els.mpesaWaitCancelBtn.addEventListener("click", () => {
      clearInterval(state.pollTimer);
      closeModal(els.mpesaWaitOverlay);
      showToast("Okay — you can pay at pickup instead.");
    });

    els.closeConfirmBtn.addEventListener("click", () => closeModal(els.confirmOverlay));
    els.confirmDoneBtn.addEventListener("click", () => closeModal(els.confirmOverlay));
    els.confirmOverlay.addEventListener("click", (e) => { if (e.target === els.confirmOverlay) closeModal(els.confirmOverlay); });

    els.trackOrderBtn.addEventListener("click", () => openModal(els.trackOverlay));
    els.heroTrackBtn.addEventListener("click", () => openModal(els.trackOverlay));
    els.closeTrackBtn.addEventListener("click", () => closeModal(els.trackOverlay));
    els.trackOverlay.addEventListener("click", (e) => { if (e.target === els.trackOverlay) closeModal(els.trackOverlay); });
    els.trackForm.addEventListener("submit", handleTrackSubmit);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeCart();
        [els.checkoutOverlay, els.confirmOverlay, els.trackOverlay].forEach(closeModal);
        // mpesaWaitOverlay is intentionally not closable via Escape — use the explicit cancel button.
      }
    });

    loadMenu();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
