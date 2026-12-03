(() => {
  const dialogs = document.querySelectorAll("dialog.service-dialog");

  document.querySelectorAll("[data-open-service]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.openService);
      if (dialog && !dialog.open) dialog.showModal();
    });
  });

  dialogs.forEach((dialog) => {
    dialog.querySelectorAll("[data-close-dialog]").forEach((button) => {
      button.addEventListener("click", () => dialog.close());
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    if (dialog.hasAttribute("data-auto-open")) dialog.showModal();
  });

  if (window.location.hash === "#emission") {
    document.querySelector('[data-open-service="emit-dialog"]')?.click();
  }
})();
