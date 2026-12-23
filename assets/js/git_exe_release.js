/* ==========================================================================
   Company: Seal and Lube, spol. s r.o.
   Author: Ing. Viliam Schneider
   File: assets/js/git_exe_release.js
   Description: Inteligentné zisťovanie verzie z GitHubu (Stale-While-Revalidate)
   s časovou značkou 15 minút a okamžitým zobrazením z localStorage.
========================================================================== */

// Doba platnosti pamäte: 15 minút (v milisekundách: 15 * 60 * 1000)
const GITHUB_CACHE_TTL = 15 * 60 * 1000;
const STORAGE_KEY = 'venvhub_github_release_cache';

/**
 * Hlavná funkcia: Okamžite zobrazí verziu z pamäte a na pozadí overí novú.
 */
async function fetchLatestGitHubRelease() {
    const versionBadge = document.getElementById('latestVersionBadge');
    const headerVersionBadge = document.getElementById('headerVersionBadge');
    const releaseInfoBox = document.getElementById('releaseInfoBox');

    const now = Date.now();
    let cachedData = null;

    // 1. KROK: Prečítanie údajov z trvalej pamäte prehliadača (localStorage)
    try {
        const rawCache = localStorage.getItem(STORAGE_KEY);
        if (rawCache) {
            cachedData = JSON.parse(rawCache);
        }
    } catch (e) {
        console.warn('Nepodarilo sa prečítať cache GitHubu');
    }

    // 2. KROK: Ak máme v pamäti staršiu verziu, IHNEĎ ju zobrazíme (0 ms čakania)
    // Týmto sa zabráni rozbitiu layoutu a čakaniu používateľa
    if (cachedData && cachedData.version) {
        applyReleaseToDOM(cachedData.version, cachedData.publishedAt, versionBadge, headerVersionBadge, releaseInfoBox);
    }

    // 3. KROK: Kontrola časovej značky (vypršalo 15 minút alebo pamäť vôbec neexistuje?)
    const isExpired = !cachedData || !cachedData.timestamp || (now - cachedData.timestamp > GITHUB_CACHE_TTL);

    if (!isExpired) {
        // Údaje sú čerstvé (mladšie ako 15 minút) -> šetríme GitHub API a končíme
        return;
    }

    // 4. KROK: TICHÝ DOTAZ NA POZADÍ (Background Revalidation)
    // Beží asynchrónne na pozadí, používateľ si nevšimne žiadne spomalenie
    try {
        const response = await fetch('https://api.github.com/repos/schnidi/VenvHub/releases/latest');
        
        if (response.ok) {
            const data = await response.json();
            const rawTagName = data.tag_name || data.name || '';

            if (rawTagName) {
                // Vyčistenie reťazca: vytiahne napr. "v2.6.13"
                const versionMatch = rawTagName.match(/v\d+(\.\d+)*/i);
                const cleanVersion = versionMatch ? versionMatch[0] : rawTagName;

                // Uloženie nového záznamu s aktuálnym časom do localStorage
                const newCacheEntry = {
                    version: cleanVersion,
                    publishedAt: data.published_at || '',
                    timestamp: now
                };

                localStorage.setItem(STORAGE_KEY, JSON.stringify(newCacheEntry));

                // Aktualizácia DOM prvkov na stránke
                applyReleaseToDOM(cleanVersion, data.published_at, versionBadge, headerVersionBadge, releaseInfoBox);
            }
        } else if (response.status === 403 || response.status === 429) {
            // Ak GitHub hlási vyčerpaný limit, posunieme časovú značku, aby sme ho nespamovali
            if (cachedData) {
                cachedData.timestamp = now;
                localStorage.setItem(STORAGE_KEY, JSON.stringify(cachedData));
            }
        }
    } catch (err) {
        // Pri výpadku internetu zostáva zobrazená posledná známa verzia z pamäte
        console.log('GitHub API dočasne nedostupné, použitá verzia z cache.');
    }
}

/**
 * Pomocná funkcia: Zapisuje verziu a dátum do prvkov v HTML
 * @param {string} version - napr. "v2.6.13"
 * @param {string} publishedAt - dátum vydania z GitHubu
 */
function applyReleaseToDOM(version, publishedAt, versionBadge, headerVersionBadge, releaseInfoBox) {
    if (!version) return;

    // 1. Zápis čistej verzie hneď za VenvHub PRO
    if (headerVersionBadge) {
        headerVersionBadge.textContent = version;
    }

    // 2. Zápis verzie do tlačidla na stiahnutie
    if (versionBadge) {
        versionBadge.textContent = `(${version})`;
    }

    // 3. Info box pod tlačidlami
    if (releaseInfoBox && publishedAt) {
        const releaseDate = new Date(publishedAt).toLocaleDateString();
        releaseInfoBox.innerHTML = `Najnovšie zostavenie: <strong>${version}</strong> | Dátum vydania: ${releaseDate}`;
    }
}