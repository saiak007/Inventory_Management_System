// ==========================================================
// script.js - small bits of interactivity in the browser
// ==========================================================

// 1. Ask "Are you sure?" before submitting any form that has data-confirm="..."
document.addEventListener("submit", function (event) {
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

// 2. Close buttons on flash messages; success messages also fade out by themselves
document.querySelectorAll(".flash").forEach(function (flash) {
  flash.querySelector(".flash-close").addEventListener("click", function () {
    flash.remove();
  });
  if (flash.classList.contains("flash-success")) {
    setTimeout(function () { flash.remove(); }, 5000);
  }
});

// 3. Filter bars: apply immediately when a dropdown changes
document.querySelectorAll("form.filters select").forEach(function (select) {
  select.addEventListener("change", function () {
    select.form.submit();
  });
});

// 4. Stock form: show how many units are available and stop impossible Stock OUTs
const stockForm = document.getElementById("stock-form");
if (stockForm) {
  const productSelect = document.getElementById("stock-product");
  const qtyInput = document.getElementById("stock-qty");
  const availableText = document.getElementById("stock-available");

  function availableQty() {
    const option = productSelect.selectedOptions[0];
    return option && option.value ? Number(option.dataset.qty) : null;
  }

  function isStockOut() {
    const checked = stockForm.querySelector('input[name="type"]:checked');
    return checked && checked.value === "OUT";
  }

  function refresh() {
    const available = availableQty();
    availableText.textContent = available === null ? "" : "Currently available: " + available;
    // For a Stock OUT you can't take more than what's available
    qtyInput.max = isStockOut() && available !== null ? available : "";
  }

  productSelect.addEventListener("change", refresh);
  stockForm.querySelectorAll('input[name="type"]').forEach(function (radio) {
    radio.addEventListener("change", refresh);
  });
  refresh();

  if (productSelect.value) {
    qtyInput.focus();
  }
}
