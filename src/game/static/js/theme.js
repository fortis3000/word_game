// Picks the light or dark variant of theme.css. Loaded in <head>, right after
// Telegram's script, so that the page is never drawn in the wrong variant.
const darkDevice = window.matchMedia('(prefers-color-scheme: dark)');

function isInTelegram() {
    return Boolean(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData);
}

function applyTheme() {
    // Outside Telegram its script still reports a color scheme, which is always "light".
    const telegramScheme = isInTelegram() ? window.Telegram.WebApp.colorScheme : null;
    const deviceScheme = darkDevice.matches ? 'dark' : 'light';
    document.documentElement.dataset.theme = telegramScheme || deviceScheme;
}

applyTheme();
if (isInTelegram()) window.Telegram.WebApp.onEvent('themeChanged', applyTheme);
darkDevice.addEventListener('change', applyTheme);
