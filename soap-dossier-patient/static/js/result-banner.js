document.querySelectorAll("[data-toast]").forEach((toast) => {
  let dismissTimer;
  const dismiss = () => {
    toast.classList.add("toast-leaving");
    toast.addEventListener("transitionend", () => toast.remove(), { once: true });
    window.setTimeout(() => toast.remove(), 250);
  };
  const scheduleDismiss = () => {
    dismissTimer = window.setTimeout(dismiss, 6500);
  };

  toast.querySelector("[data-dismiss-toast]")?.addEventListener("click", dismiss);
  toast.addEventListener("mouseenter", () => window.clearTimeout(dismissTimer));
  toast.addEventListener("focusin", () => window.clearTimeout(dismissTimer));
  toast.addEventListener("mouseleave", scheduleDismiss);
  toast.addEventListener("focusout", scheduleDismiss);
  scheduleDismiss();
});
