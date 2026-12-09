(() => {
  const root = document.documentElement;
  const status = document.querySelector("[data-font-size-status]");
  const steps = [90, 100, 110, 120, 130];
  const key = "sgneighbourhood-font-size";
  let size = 100;

  try {
    const saved = Number(localStorage.getItem(key));
    if (steps.includes(saved)) size = saved;
  } catch {
    if (status) status.textContent = "Text size preference could not be loaded.";
  }

  function apply(save) {
    root.style.fontSize = `${size}%`;
    document.querySelectorAll("[data-font-decrease]").forEach(button => { button.disabled = size === steps[0]; });
    document.querySelectorAll("[data-font-increase]").forEach(button => { button.disabled = size === steps[steps.length - 1]; });
    if (status) status.textContent = `Text size: ${size} percent`;
    if (!save) return;
    try {
      localStorage.setItem(key, String(size));
    } catch {
      if (status) status.textContent = `Text size changed to ${size} percent; this browser could not save the preference.`;
    }
  }

  document.querySelectorAll("[data-font-decrease]").forEach(button => button.addEventListener("click", () => {
    size = steps[Math.max(0, steps.indexOf(size) - 1)];
    apply(true);
  }));
  document.querySelectorAll("[data-font-reset]").forEach(button => button.addEventListener("click", () => {
    size = 100;
    apply(true);
  }));
  document.querySelectorAll("[data-font-increase]").forEach(button => button.addEventListener("click", () => {
    size = steps[Math.min(steps.length - 1, steps.indexOf(size) + 1)];
    apply(true);
  }));
  apply(false);
})();
