/* ==========================================================================
   Company: Seal and Lube, spol. s r.o.
   Author: Ing. Viliam Schneider
   File: assets/js/horne_menu.js
   Description: Správa navigácie, sessionStorage kešovanie a Showcase Karusel
========================================================================== */

let menuTranslations = null;

document.addEventListener('DOMContentLoaded', () => {
    initLanguageSwitcher();
    initMobileMenu();

    // 1. Zistiť jazyk: z URL -> pamäť prehliadača -> x-default tag
    const urlParams = new URLSearchParams(window.location.search);
    let lang = urlParams.get('lang');

    if (!lang) {
        lang = localStorage.getItem('venvhub_lang') || getDefaultLanguage();
    }

    // 2. Načítať jazyk a obsah
    window.loadLanguage(lang, false);
});

/**
 * Zistí predvolený jazyk z <link rel="alternate" hreflang="x-default">
 */
function getDefaultLanguage() {
    const xDefaultLink = document.querySelector('link[hreflang="x-default"]');
    if (xDefaultLink && xDefaultLink.getAttribute('href')) {
        const match = xDefaultLink.getAttribute('href').match(/lang=([a-zA-Z-]+)/);
        if (match && match[1]) {
            return match[1];
        }
    }
    return 'sk';
}

/**
 * Načíta preklady horného menu (s využitím bleskovej kešky)
 */
async function loadMenuTranslations(lang) {
    try {
        if (!menuTranslations) {
            const cachedMenu = sessionStorage.getItem('venvhub_preklady_menu');
            if (cachedMenu) {
                menuTranslations = JSON.parse(cachedMenu);
            } else {
                const response = await fetch('assets/preklady_menu.json');
                if (response.ok) {
                    menuTranslations = await response.json();
                    try {
                        sessionStorage.setItem('venvhub_preklady_menu', JSON.stringify(menuTranslations));
                    } catch (e) {}
                }
            }
        }

        if (menuTranslations && menuTranslations[lang]) {
            document.querySelectorAll('[data-i18n]').forEach(el => {
                const key = el.getAttribute('data-i18n');
                if (menuTranslations[lang][key]) {
                    const currentYear = new Date().getFullYear();
                    el.textContent = menuTranslations[lang][key].replace('{year}', currentYear);
                }
            });
        }
    } catch (error) {
        console.error('Chyba prekladov menu:', error);
    }
}

/**
 * Hlavná funkcia pre načítanie obsahu s okamžitým čítaním z pamäte RAM
 */
window.loadLanguage = async function(lang, pushToHistory = true) {
    const container = document.getElementById('content-container');
    const label = document.getElementById('currentLangLabel');
    const filePath = `${lang}/index_text.html`;
    const cacheKey = `venvhub_html_${lang}`;

    localStorage.setItem('venvhub_lang', lang);

    const newUrl = `${window.location.pathname}?lang=${lang}${window.location.hash}`;
    if (pushToHistory) {
        window.history.pushState({ lang: lang }, '', newUrl);
    } else {
        window.history.replaceState({ lang: lang }, '', newUrl);
    }

    try {
        // 1. Preklad položiek v hornom menu a prepínači témy
        await loadMenuTranslations(lang);

        // 2. SEO metadáta
        if (typeof updateSEOMetadata === 'function') {
            updateSEOMetadata(lang);
        }

        // 3. Načítanie tela stránky: Najprv skúsime pamäť RAM
        let htmlContent = sessionStorage.getItem(cacheKey);

        if (!htmlContent) {
            const response = await fetch(filePath);
            if (!response.ok) {
                throw new Error(`Súbor ${filePath} neexistuje.`);
            }
            htmlContent = await response.text();
            try {
                sessionStorage.setItem(cacheKey, htmlContent);
            } catch (e) {}
        }

        if (container) {
            container.innerHTML = htmlContent;
        }

        if (label) {
            label.textContent = lang === 'sk' ? 'Slovenčina' : (lang === 'en' ? 'English' : lang.toUpperCase());
        }

        // 4. Inicializácia Showcase Karuselu po vložení HTML
        initShowcaseSlider();

        // 5. Zvýrazňovanie menu pri skrolovaní
        initNavigationHighlight();

        // 6. Dotiahnutie verzie z GitHubu (stale-while-revalidate)
        if (typeof fetchLatestGitHubRelease === 'function') {
            fetchLatestGitHubRelease();
        }

        // 7. Aktualizácia preklikov s aktuálnym jazykom
        const navFeatures = document.getElementById('navFeaturesLink');
        if (navFeatures) navFeatures.href = `features.html?lang=${lang}`;

        const navManual = document.querySelector('a[data-i18n="nav_manual"]');
        if (navManual) navManual.href = `manual/index-manual.html?lang=${lang}`;

        const promoFeaturesBtn = document.getElementById('promoFeaturesBtn');
        if (promoFeaturesBtn) promoFeaturesBtn.href = `features.html?lang=${lang}`;

    } catch (error) {
        console.error('Chyba načítania obsahu:', error);
        if (container) {
            container.innerHTML = `<div style="color: red; padding: 20px;">Chyba: ${error.message}</div>`;
        }
    }

    document.getElementById('langDropdown')?.classList.remove('show');
};

window.addEventListener('popstate', () => {
    const urlParams = new URLSearchParams(window.location.search);
    const lang = urlParams.get('lang') || getDefaultLanguage();
    window.loadLanguage(lang, false);
});

/**
 * Inicializácia Showcase Karuselu (plynulé posúvanie screenshotov bez skákania výšky)
 */
function initShowcaseSlider() {
    const slider = document.getElementById('showcaseSlider');
    if (!slider || slider.dataset.initialized) return;
    slider.dataset.initialized = 'true';

    const slides = slider.querySelectorAll('.slider-slide');
    const dots = slider.querySelectorAll('.slider-dot');
    const caption = document.getElementById('sliderCaption');
    const prevBtn = document.getElementById('sliderPrevBtn');
    const nextBtn = document.getElementById('sliderNextBtn');

    if (!slides.length) return;

    let currentIndex = 0;

    function goToSlide(index) {
        if (index < 0) index = slides.length - 1;
        if (index >= slides.length) index = 0;
        currentIndex = index;

        // Prepnutie aktívneho slidu
        slides.forEach((slide, i) => {
            slide.classList.toggle('active', i === currentIndex);
        });

        // Prepnutie aktívnej bodky
        dots.forEach((dot, i) => {
            dot.classList.toggle('active', i === currentIndex);
        });

        // Aktualizácia popisu pod obrázkom
        if (caption && slides[currentIndex]) {
            caption.textContent = slides[currentIndex].getAttribute('data-title') || '';
        }
    }

    if (prevBtn) prevBtn.addEventListener('click', () => goToSlide(currentIndex - 1));
    if (nextBtn) nextBtn.addEventListener('click', () => goToSlide(currentIndex + 1));

    dots.forEach((dot) => {
        dot.addEventListener('click', (e) => {
            const idx = parseInt(e.target.getAttribute('data-index'), 10);
            if (!isNaN(idx)) goToSlide(idx);
        });
    });

    // Podpora pre dotykové potiahnutie prstom na mobile (Touch Swipe)
    let touchStartX = 0;
    slider.addEventListener('touchstart', (e) => {
        touchStartX = e.changedTouches[0].screenX;
    }, { passive: true });

    slider.addEventListener('touchend', (e) => {
        const touchEndX = e.changedTouches[0].screenX;
        if (touchStartX - touchEndX > 50) goToSlide(currentIndex + 1); // Potiahnutie doľava
        if (touchEndX - touchStartX > 50) goToSlide(currentIndex - 1); // Potiahnutie doprava
    }, { passive: true });
}

function initLanguageSwitcher() {
    const langBtn = document.getElementById('langBtn');
    const langDropdown = document.getElementById('langDropdown');

    if (!langBtn || !langDropdown || langBtn.dataset.listener) return;
    langBtn.dataset.listener = 'true';

    langBtn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        langDropdown.classList.toggle('show');
    });

    langDropdown.querySelectorAll('a').forEach(link => {
        link.addEventListener('click', (e) => {
            e.preventDefault();
            const targetLang = link.getAttribute('data-lang');
            if (targetLang) {
                window.loadLanguage(targetLang);
            }
        });
    });

    document.addEventListener('click', (e) => {
        if (!langBtn.contains(e.target) && !langDropdown.contains(e.target)) {
            langDropdown.classList.remove('show');
        }
    });
}

function initMobileMenu() {
    const menuToggle = document.getElementById('menuToggle');
    const navMenu = document.querySelector('.nav-menu');

    if (!menuToggle || !navMenu) return;

    menuToggle.addEventListener('click', (e) => {
        e.stopPropagation();
        navMenu.classList.toggle('active');
        menuToggle.textContent = navMenu.classList.contains('active') ? '✕' : '☰';
    });

    navMenu.querySelectorAll('a').forEach(link => {
        link.addEventListener('click', () => {
            navMenu.classList.remove('active');
            menuToggle.textContent = '☰';
        });
    });

    document.addEventListener('click', (e) => {
        if (!navMenu.contains(e.target) && !menuToggle.contains(e.target)) {
            navMenu.classList.remove('active');
            menuToggle.textContent = '☰';
        }
    });
}

function initNavigationHighlight() {
    const navLinks = document.querySelectorAll('.nav-menu a');
    const sections = document.querySelectorAll('section');

    if (navLinks.length === 0 || sections.length === 0) return;

    window.addEventListener('scroll', () => {
        let current = '';
        sections.forEach(section => {
            const sectionTop = section.offsetTop - 100;
            if (window.scrollY >= sectionTop) {
                current = section.getAttribute('id');
            }
        });

        navLinks.forEach(link => {
            link.classList.remove('active');
            if (current && link.getAttribute('href') === `#${current}`) {
                link.classList.add('active');
            }
        });
    });
}