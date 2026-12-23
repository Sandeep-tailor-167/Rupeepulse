/* Odometer-style number animation. Respects prefers-reduced-motion. */
(function () {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function formatINR(value) {
    const n = Number(value) || 0;
    const sign = n < 0 ? "-" : "";
    return sign + "₹" + Math.abs(Math.round(n)).toLocaleString("en-IN");
  }

  /**
   * animateNumber(el, to, {prefix, suffix, decimals})
   * Rolls digits from current displayed value to `to`.
   */
  function animateNumber(el, to, opts = {}) {
    if (!el) return;
    const { prefix = "", suffix = "", decimals = 0 } = opts;
    const target = Number(to) || 0;
    const fmt = (v) => prefix + v.toLocaleString("en-IN", {
      minimumFractionDigits: decimals, maximumFractionDigits: decimals,
    }) + suffix;
    if (reduceMotion) { el.textContent = fmt(target); return; }

    const start = parseFloat(el.dataset.value || "0");
    const dur = 600;
    const t0 = performance.now();
    function step(now) {
      const p = Math.min(1, (now - t0) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      const v = start + (target - start) * eased;
      el.textContent = fmt(v);
      if (p < 1) requestAnimationFrame(step);
      else el.dataset.value = String(target);
    }
    el.dataset.value = String(target);
    requestAnimationFrame(step);
  }

  window.RP = window.RP || {};
  window.RP.anim = { animateNumber, formatINR, reduceMotion };
})();
