/* Login page: Firebase "Continue with Google" → backend session JWT. */
(function () {
  const statusEl = document.getElementById('loginStatus');
  const btn = document.getElementById('googleSignInBtn');

  function setStatus(msg, isErr) {
    if (!statusEl) return;
    statusEl.textContent = msg || '';
    statusEl.className = 'text-xs mt-3 ' + (isErr ? 'text-jungle-error' : 'text-jungle-on-surface-variant');
  }

  // Returning from Gmail OAuth callback?
  const params = new URLSearchParams(location.search);
  if (params.get('gmail_connected')) {
    setStatus('Gmail connected — starting scan…');
    setTimeout(() => { location.href = 'profile.html'; }, 800);
    return;
  }
  if (params.get('gmail_error')) {
    setStatus('Gmail connect failed: ' + params.get('gmail_error'), true);
  }

  // Already signed in?
  if (RP.token()) { location.href = 'dashboard.html'; return; }

  const cfg = window.RP_FIREBASE_CONFIG || {};
  const configured = cfg.apiKey && !cfg.apiKey.startsWith('PASTE');
  if (!configured) {
    setStatus('Firebase is not configured yet — see docs/SETUP.md (firebase-config.js).', true);
    if (btn) btn.disabled = true;
    return;
  }

  // Load Firebase compat SDKs lazily
  function loadScript(src) {
    return new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = src; s.onload = res; s.onerror = rej;
      document.head.appendChild(s);
    });
  }

  (async () => {
    try {
      await loadScript('https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js');
      await loadScript('https://www.gstatic.com/firebasejs/10.12.2/firebase-auth-compat.js');
      firebase.initializeApp(cfg);

      async function finishLogin(cred) {
        const idToken = await cred.user.getIdToken();
        const session = await RP.api('/auth/firebase', {
          method: 'POST',
          redirectOn401: false,
          body: JSON.stringify({ id_token: idToken }),
        });
        RP.saveSession(session.token, session.user);
        location.href = 'dashboard.html';
      }

      // Email + password (requires Email/Password provider enabled in Firebase)
      const emailIn = document.getElementById('emailInput');
      const passIn = document.getElementById('passwordInput');
      const signInBtn = document.getElementById('emailSignInBtn');
      const signUpBtn = document.getElementById('emailSignUpBtn');
      const auth = firebase.auth();

      async function emailAuth(mode) {
        const email = emailIn.value.trim();
        const password = passIn.value;
        if (!email || !password) { setStatus('Enter email and password.', true); return; }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
          setStatus('That email address looks invalid — check for typos.', true); return;
        }
        setStatus(mode === 'up' ? 'Creating account…' : 'Signing in…');
        try {
          const cred = mode === 'up'
            ? await auth.createUserWithEmailAndPassword(email, password)
            : await auth.signInWithEmailAndPassword(email, password);
          await finishLogin(cred);
        } catch (e) {
          setStatus((e.code === 'auth/user-not-found' ? 'No account for that email — try Create account.' :
                      e.code === 'auth/wrong-password' || e.code === 'auth/invalid-credential' ? 'Wrong email or password.' :
                      e.message || String(e)), true);
        }
      }
      if (signInBtn) signInBtn.addEventListener('click', () => emailAuth('in'));
      if (signUpBtn) signUpBtn.addEventListener('click', () => emailAuth('up'));
      [emailIn, passIn].forEach(el => el && el.addEventListener('keydown', e => {
        if (e.key === 'Enter') emailAuth('in');
      }));

      const provider = new firebase.auth.GoogleAuthProvider();
      provider.addScope('email');
      provider.addScope('profile');

      if (btn) btn.addEventListener('click', async () => {
        setStatus('Signing in…');
        try {
          const cred = await firebase.auth().signInWithPopup(provider);
          await finishLogin(cred);
        } catch (e) {
          setStatus('Sign-in failed: ' + (e.message || e), true);
        }
      });
      if (btn) btn.disabled = false;
    } catch (e) {
      setStatus('Could not load Firebase SDK: ' + e, true);
    }
  })();
})();
