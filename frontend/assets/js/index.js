// If a session exists go straight to the dashboard.
if (localStorage.getItem('rp_token')) location.replace('dashboard.html');
else location.replace('login.html');
