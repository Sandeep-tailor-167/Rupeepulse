/* Login page logic: dev email/password (login + register toggle) + Google OAuth. */
(function () {
  const form = document.getElementById("loginForm");
  const errBox = document.getElementById("loginError");
  const googleBtn = document.getElementById("googleBtn");
  const toggle = document.getElementById("toRegister");

  if (googleBtn) {
    googleBtn.addEventListener("click", () => { window.location.href = "/api/auth/google"; });
  }

  if (toggle && form) {
    toggle.addEventListener("click", (e) => {
      e.preventDefault();
      const isReg = form.dataset.mode !== "register";
      form.dataset.mode = isReg ? "register" : "login";
      form.querySelector('button[type="submit"]').textContent =
        isReg ? "Create account" : "Sign in & sync transactions";
      toggle.textContent = isReg ? "Have an account? Sign in" : "No account? Register";
    });
  }

  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.hidden = true;
    const email = document.getElementById("loginEmail").value.trim();
    const password = document.getElementById("loginPassword").value;
    const consent = document.getElementById("emailConsent");
    if (consent && !consent.checked) {
      errBox.textContent = "Please allow email access to continue.";
      errBox.hidden = false;
      return;
    }
    const endpoint = form.dataset.mode === "register" ? "/auth/register" : "/auth/login";
    try {
      const res = await fetch("/api" + endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password, display_name: "" }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) throw new Error((body && body.detail) || "Request failed");
      localStorage.setItem("rp_token", body.access_token);
      localStorage.setItem("rp_user", JSON.stringify(body.user));
      window.location.href = "dashboard.html";
    } catch (err) {
      errBox.textContent = typeof err.message === "string" ? err.message : "Request failed";
      errBox.hidden = false;
    }
  });
})();
