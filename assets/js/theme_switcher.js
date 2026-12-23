/* ========================================================
   Company: Seal and Lube, spol. s r.o.
   File: assets/js/theme_switcher.js
   Description: Robust CSS theme switcher
======================================================== */

// Okamžité nastavenie uloženej témy ešte pred vykreslením
(function () {
    const savedTheme = localStorage.getItem('venvhub_theme') || 'dark';
    document.documentElement.setAttribute('data-theme', savedTheme);
})();

/**
 * Prepne CSS súbor v hlavičke
 */
window.setTheme = function (themeName) {
    localStorage.setItem('venvhub_theme', themeName);
    document.documentElement.setAttribute('data-theme', themeName);

    const themeLink = document.getElementById('theme-style');
    if (themeLink) {
        // Bezpečne nahradí theme-dark.css za theme-light.css (alebo naopak) bez ohľadu na podzložku
        const currentHref = themeLink.getAttribute('href');
        if (currentHref) {
            const newHref = currentHref.replace(/theme-[a-z]+\.css/i, `theme-${themeName}.css`);
            themeLink.setAttribute('href', newHref);
        }
    }

    // Zosynchronizovať všetky selecty na stránke
    document.querySelectorAll('#themeSelect').forEach(select => {
        select.value = themeName;
    });
};

// Po načítaní DOM nastavíme select a aktivujeme poslucháč
document.addEventListener('DOMContentLoaded', () => {
    const savedTheme = localStorage.getItem('venvhub_theme') || 'dark';
    
    // Uistiť sa, že link v hlavičke zodpovedá uloženej téme
    window.setTheme(savedTheme);

    // Obsluha prepínača
    document.querySelectorAll('#themeSelect').forEach(select => {
        select.value = savedTheme;
        select.addEventListener('change', (e) => {
            window.setTheme(e.target.value);
        });
    });
});