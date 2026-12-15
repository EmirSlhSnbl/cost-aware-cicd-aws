// Sepet ve indirim kodu tarayıcıda tutulur (localStorage). Sunucuda oturum durumu yok.
(function () {
  "use strict";
  var CART_KEY = "cart-v2";
  var PROMO_KEY = "promo-v2";
  var FREE_SHIPPING = 500;
  var SHIPPING_FEE = 49.90;

  function loadCart() {
    try { return JSON.parse(localStorage.getItem(CART_KEY)) || {}; } catch (e) { return {}; }
  }
  function saveCart(c) {
    try { localStorage.setItem(CART_KEY, JSON.stringify(c)); } catch (e) { /* özel pencere */ }
  }
  function loadPromo() {
    try { return localStorage.getItem(PROMO_KEY) || ""; } catch (e) { return ""; }
  }
  function savePromo(code) {
    try {
      if (code) localStorage.setItem(PROMO_KEY, code);
      else localStorage.removeItem(PROMO_KEY);
    } catch (e) { /* özel pencere */ }
  }
  function totalCount(c) {
    return Object.keys(c).reduce(function (n, k) { return n + (c[k] || 0); }, 0);
  }
  function updateBadge() {
    var el = document.getElementById("cart-count");
    if (el) el.textContent = totalCount(loadCart());
  }

  var toastTimer = null;
  function showToast(msg) {
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("show"); }, 2200);
  }

  function changeQty(id, delta) {
    var c = loadCart();
    var next = (c[id] || 0) + delta;
    if (next <= 0) delete c[id];
    else c[id] = next;
    saveCart(c);
    updateBadge();
    renderCart();
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest("button");
    if (!btn) return;
    if (btn.classList.contains("add")) {
      changeQty(btn.dataset.id, 1);
      showToast("Kitap sepete eklendi");
    } else if (btn.classList.contains("qty-inc")) {
      changeQty(btn.dataset.id, 1);
    } else if (btn.classList.contains("qty-dec")) {
      changeQty(btn.dataset.id, -1);
    } else if (btn.classList.contains("qty-remove")) {
      var c = loadCart();
      delete c[btn.dataset.id];
      saveCart(c);
      updateBadge();
      renderCart();
    } else if (btn.id === "clear") {
      saveCart({});
      savePromo("");
      updateBadge();
      renderCart();
      showToast("Sepet temizlendi");
    } else if (btn.id === "apply-promo") {
      var input = document.getElementById("promo-input");
      var msg = document.getElementById("promo-msg");
      var code = input ? input.value.trim().toUpperCase() : "";
      if (code === "FINOPS10") {
        savePromo(code);
        if (msg) { msg.textContent = "FINOPS10 uygulandı (%10 indirim)."; msg.style.color = "#0f766e"; }
        renderCart();
      } else {
        savePromo("");
        if (msg) { msg.textContent = "Geçersiz kod. Deneme kodu: FINOPS10"; msg.style.color = "#dc2626"; }
        renderCart();
      }
    } else if (btn.id === "checkout-btn") {
      var cartNow = loadCart();
      if (totalCount(cartNow) === 0) {
        showToast("Sepetiniz boş");
        return;
      }
      var orderNo = "KD-2026-" + Math.floor(1000 + Math.random() * 9000);
      var box = document.getElementById("order-result");
      var grand = document.getElementById("cart-total");
      if (box) {
        box.hidden = false;
        box.textContent = "Demo siparişiniz alındı (" + orderNo + " · " + (grand ? grand.textContent : "0.00") + " ₺). Ödeme alınmaz; bu ekran durumsuz e-ticaret akışını göstermek içindir.";
      }
      saveCart({});
      savePromo("");
      updateBadge();
      renderCart();
    }
  });

  function renderCart() {
    var box = document.getElementById("cart-items");
    if (!box) return;
    fetch("/api/products").then(function (r) { return r.json(); }).then(function (list) {
      var c = loadCart();
      var subtotal = 0;
      box.textContent = "";

      list.forEach(function (p) {
        var q = c[String(p.id)] || 0;
        if (!q) return;
        subtotal += q * p.price;

        var row = document.createElement("div");
        row.className = "cart-row";

        var info = document.createElement("div");
        info.className = "cart-item-info";

        var cover = document.createElement("div");
        cover.className = "mini-cover";
        cover.style.background = "linear-gradient(135deg," + p.cover_from + "," + p.cover_to + ")";

        var textWrap = document.createElement("div");
        var title = document.createElement("strong");
        title.textContent = p.name;
        var sub = document.createElement("div");
        sub.style.fontSize = "0.82rem";
        sub.style.color = "#475569";
        sub.textContent = p.author + " · " + p.price.toFixed(2) + " ₺";
        textWrap.appendChild(title);
        textWrap.appendChild(sub);

        info.appendChild(cover);
        info.appendChild(textWrap);

        var controls = document.createElement("div");
        controls.className = "qty-group";

        var dec = document.createElement("button");
        dec.type = "button"; dec.className = "qty-btn qty-dec"; dec.dataset.id = p.id; dec.textContent = "−";
        var qty = document.createElement("strong");
        qty.textContent = String(q);
        var inc = document.createElement("button");
        inc.type = "button"; inc.className = "qty-btn qty-inc"; inc.dataset.id = p.id; inc.textContent = "+";
        var lineTotal = document.createElement("span");
        lineTotal.style.minWidth = "86px";
        lineTotal.style.textAlign = "right";
        lineTotal.style.fontWeight = "700";
        lineTotal.textContent = (q * p.price).toFixed(2) + " ₺";
        var rem = document.createElement("button");
        rem.type = "button"; rem.className = "btn-danger qty-remove"; rem.dataset.id = p.id;
        rem.style.padding = "0.3rem 0.55rem"; rem.style.fontSize = "0.78rem"; rem.textContent = "Sil";

        controls.appendChild(dec);
        controls.appendChild(qty);
        controls.appendChild(inc);
        controls.appendChild(lineTotal);
        controls.appendChild(rem);

        row.appendChild(info);
        row.appendChild(controls);
        box.appendChild(row);
      });

      if (!box.children.length) {
        var empty = document.createElement("p");
        empty.style.color = "#475569";
        empty.textContent = "Sepetiniz şu an boş. Ürünler sayfasından kitap ekleyebilirsiniz.";
        box.appendChild(empty);
      }

      var promo = loadPromo();
      var discount = promo === "FINOPS10" ? subtotal * 0.10 : 0;
      var afterDiscount = Math.max(0, subtotal - discount);
      var shipping = afterDiscount === 0 || afterDiscount >= FREE_SHIPPING ? 0 : SHIPPING_FEE;
      var grand = afterDiscount + shipping;

      var set = function (id, val) { var el = document.getElementById(id); if (el) el.textContent = val; };
      set("cart-subtotal", subtotal.toFixed(2) + " ₺");
      set("cart-discount", discount > 0 ? "−" + discount.toFixed(2) + " ₺" : "0.00 ₺");
      set("cart-shipping", shipping === 0 ? "Ücretsiz" : shipping.toFixed(2) + " ₺");
      set("cart-total", grand.toFixed(2));

      var shipText = document.getElementById("shipping-text");
      var shipFill = document.getElementById("shipping-fill");
      if (shipText && shipFill) {
        var pct = Math.min(100, (afterDiscount / FREE_SHIPPING) * 100);
        shipFill.style.width = pct.toFixed(0) + "%";
        if (afterDiscount === 0) {
          shipText.textContent = "500 ₺ ve üzeri siparişlerde ücretsiz kargo!";
        } else if (afterDiscount >= FREE_SHIPPING) {
          shipText.textContent = "Tebrikler! Ücretsiz kargo kazandınız.";
        } else {
          shipText.textContent = "Ücretsiz kargo için " + (FREE_SHIPPING - afterDiscount).toFixed(2) + " ₺ daha ekleyin.";
        }
      }
    });
  }

  updateBadge();
  renderCart();
})();
