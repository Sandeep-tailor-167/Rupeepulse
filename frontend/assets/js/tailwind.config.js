/* Shared Tailwind theme config — loaded after the Tailwind Play CDN script. */
tailwind.config = {
  theme: {
    extend: {
      colors: {
        'jungle-bg': '#EFECE6',
        'jungle-surface-lowest': '#F4F1EB',
        'jungle-surface-low': '#FAF9F7',
        'jungle-surface': '#FAF9F7',
        'jungle-surface-high': '#E7E1D8',
        'jungle-surface-highest': '#DCD4C8',
        'jungle-on-surface': '#2B140E',
        'jungle-on-surface-variant': '#4A2218',
        'jungle-outline': '#5C5F4D',
        'jungle-outline-variant': '#C9C0B5',
        'jungle-primary': '#4A2218',
        'jungle-on-primary': '#FAF9F7',
        'jungle-primary-container': '#2B140E',
        'jungle-on-primary-container': '#FAF9F7',
        'jungle-secondary': '#8F5720',
        'jungle-on-secondary': '#FAF9F7',
        'jungle-secondary-container': '#C88A4B',
        'jungle-tertiary': '#565A48',
        'jungle-error': '#991B1B',
        'jungle-error-container': '#FEE2E2',
        'jungle-on-error-container': '#7F1D1D',
      },
      fontFamily: {
        'display': ['"Playfair Display"', 'serif'],
        'body': ['"DM Sans"', 'sans-serif'],
        'mono': ['"DM Mono"', 'monospace'],
      },
      borderRadius: {
        'sm': '8px',
        'DEFAULT': '10px',
        'md': '14px',
        'lg': '18px',
        'full': '9999px',
      },
    },
  },
};
