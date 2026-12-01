document.querySelectorAll("[data-dialog]").forEach((opener) => {
  const dialog = document.getElementById(opener.dataset.dialog);
  opener.addEventListener("click", () => {
    dialog.showModal();
    opener.setAttribute("aria-expanded", "true");
  });
  dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
  dialog.addEventListener("close", () => {
    opener.setAttribute("aria-expanded", "false");
    opener.focus();
  });
});

document.querySelectorAll(".password-toggle").forEach((button) => {
  const field = document.getElementById(button.getAttribute("aria-controls"));
  button.addEventListener("click", () => {
    const show = field.type === "password";
    field.type = show ? "text" : "password";
    button.textContent = show ? "Ẩn" : "Hiện";
    button.setAttribute("aria-label", (show ? "Ẩn " : "Hiện ") + field.labels[0].textContent.toLowerCase());
    button.setAttribute("aria-pressed", String(show));
  });
});

const checkoutLink = document.querySelector(".checkout-link");
if (checkoutLink) {
  const quantities = [...document.querySelectorAll(".cart-quantity-form input[type=number]")];
  const warning = document.querySelector(".cart-unsaved");
  function reflectPendingChanges() {
    const dirty = quantities.some(input => input.value !== input.defaultValue);
    warning.hidden = !dirty;
    checkoutLink.hidden = dirty;
  }
  quantities.forEach(input => input.addEventListener("input", reflectPendingChanges));
  window.addEventListener("pageshow", reflectPendingChanges);
}

document.querySelectorAll(".card-variants select").forEach((select) => {
  const card = select.closest(".product-card");
  function showVariant() {
    const option = select.selectedOptions[0];
    const available = Number(option.dataset.stock) > 0;
    const stock = card.querySelector(".stock");
    stock.textContent = available ? "Còn hàng" : "Hết hàng";
    stock.classList.toggle("available", available);
    card.querySelector(".card-image img").src = option.dataset.image;
    card.querySelector(".card-bottom strong").textContent = option.dataset.price;
    card.querySelectorAll("a").forEach(link => { link.href = option.value; });
  }
  select.addEventListener("change", showVariant);
  window.addEventListener("pageshow", showVariant);
});
