/* ============================================================================
   OpenCaseLaw — shared chrome + i18n (v3)
   Renders the nav + footer into [data-nav] / [data-foot] placeholders from one
   source, holds the shared nav/footer strings (de/fr/it/rm/en), and exposes
   OCL.init({active, i18n, onReady}) for per-page strings and data wiring.
   ========================================================================= */
(function () {
  var SHARED = {
    de:{foot_suggest:'Vorschlag machen',foot_mcp:'MCP-Server',foot_cli:'Recherche-CLI',foot_word:'Word-Add-in (Recherche)',foot_citecheck:'citecheck (Prüfung in Word)',foot_integrity:'Integrität',foot_standards:'Standards',foot_methodology:'Methodik',
      skip:'Zum Inhalt springen',nav_search:'Suche',nav_courts:'Gerichte',nav_laws:'Gesetze',nav_connect:'Verbinden →',nav_quality:'Qualität',
      foot_browse:'Durchsuchen',foot_build:'Entwickeln',foot_trust:'Vertrauen',foot_coverage:'Abdeckung',foot_stats:'Statistik',foot_posters:'Poster',foot_scholarship:'Literatur',foot_about:'Über uns',
      foot_tag:'Das vollständige offene Verzeichnis der Schweizer Rechtsprechung. CC0-Datensatz, MIT-Code.',foot_legal:'Korpus CC0 · Code MIT'},
    fr:{foot_suggest:'Faire une suggestion',foot_mcp:'Serveur MCP',foot_cli:'CLI de recherche',foot_word:'Complément Word (recherche)',foot_citecheck:'citecheck (contrôle dans Word)',foot_integrity:'Intégrité',foot_standards:'Normes',foot_methodology:'Méthodologie',
      skip:'Aller au contenu',nav_search:'Recherche',nav_courts:'Tribunaux',nav_laws:'Lois',nav_connect:'Connexion →',nav_quality:'Qualité',
      foot_browse:'Parcourir',foot_build:'Développer',foot_trust:'Confiance',foot_coverage:'Couverture',foot_stats:'Statistiques',foot_posters:'Affiches',foot_scholarship:'Doctrine',foot_about:'À propos',
      foot_tag:'Le registre ouvert complet de la jurisprudence suisse. Jeu de données CC0, code MIT.',foot_legal:'Corpus CC0 · Code MIT'},
    it:{foot_suggest:'Fare una proposta',foot_mcp:'Server MCP',foot_cli:'CLI di ricerca',foot_word:'Componente Word (ricerca)',foot_citecheck:'citecheck (controllo in Word)',foot_integrity:'Integrità',foot_standards:'Standard',foot_methodology:'Metodologia',
      skip:'Vai al contenuto',nav_search:'Ricerca',nav_courts:'Tribunali',nav_laws:'Leggi',nav_connect:'Collega →',nav_quality:'Qualità',
      foot_browse:'Sfoglia',foot_build:'Sviluppa',foot_trust:'Fiducia',foot_coverage:'Copertura',foot_stats:'Statistiche',foot_posters:'Manifesti',foot_scholarship:'Dottrina',foot_about:'Chi siamo',
      foot_tag:'Il registro aperto completo della giurisprudenza svizzera. Dataset CC0, codice MIT.',foot_legal:'Corpus CC0 · Codice MIT'},
    rm:{foot_suggest:'Far ina proposta',foot_mcp:'Server MCP',foot_cli:'CLI da retschertga',foot_word:'Add-in Word (retschertga)',foot_citecheck:'citecheck (controlla en Word)',foot_integrity:'Integritad',foot_standards:'Standards',foot_methodology:'Metodologia',
      skip:'Ir al cuntegn',nav_search:'Tschertga',nav_courts:'Dretgiras',nav_laws:'Leschas',nav_connect:'Connectar →',nav_quality:'Qualitad',
      foot_browse:'Tschertgar',foot_build:'Sviluppar',foot_trust:'Confidenza',foot_coverage:'Cuvertura',foot_stats:'Statistica',foot_posters:'Placats',foot_scholarship:'Litteratura',foot_about:'Davart nus',
      foot_tag:'Il register avert cumplet da la giurisprudenza svizra. Set da datas CC0, code MIT.',foot_legal:'Corpus CC0 · Code MIT'},
    en:{foot_suggest:'Suggest something',foot_mcp:'MCP server',foot_cli:'Research CLI',foot_word:'Word add-in (research)',foot_citecheck:'citecheck (checks in Word)',foot_integrity:'Integrity',foot_standards:'Standards',foot_methodology:'Methodology',
      skip:'Skip to content',nav_search:'Search',nav_courts:'Courts',nav_laws:'Laws',nav_connect:'Connect →',nav_quality:'Quality',
      foot_browse:'Browse',foot_build:'Build',foot_trust:'Trust',foot_coverage:'Coverage',foot_stats:'Statistics',foot_posters:'Posters',foot_scholarship:'Scholarship',foot_about:'About',
      foot_tag:'The complete open record of Swiss case law. CC0 dataset, MIT code.',foot_legal:'Corpus CC0 · Code MIT'}
  };
  var LANGS = ['de','fr','it','rm','en'];
  // A page written out in one language (/citecheck/fr/, scripts/build_page_languages.mjs) is that
  // language; elsewhere ?lang=, then the last choice, then German.
  var pinned = document.documentElement.getAttribute('data-ocl-lang');
  var qp = new URLSearchParams(location.search).get('lang');
  var stored = null; try { stored = localStorage.getItem('lang'); } catch (e) {}
  var chosen = (pinned && SHARED[pinned]) ? pinned : (qp && SHARED[qp]) ? qp : null;
  var lang = chosen || ((stored && SHARED[stored]) ? stored : 'de');
  if (chosen) { try { localStorage.setItem('lang', chosen); } catch (e) {} }

  var DICT = {};
  function setDict(extra) { LANGS.forEach(function (l) { DICT[l] = Object.assign({}, SHARED[l] || {}, (extra && extra[l]) || {}); }); }
  setDict();
  function t(k) { return (DICT[lang] || DICT.de)[k] || DICT.de[k] || k; }
  function fmt(n) { return n == null ? '—' : n.toLocaleString('de-CH'); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' })[c]; }); }

  function cur(active, key) { return active === key ? ' aria-current="page"' : ''; }
  function navHTML(active) {
    return '<header class="nav"><div class="wrap">' +
      '<a class="brand" href="/"><span class="glyph">+</span> opencaselaw.ch</a>' +
      '<button class="nav-burger" aria-label="Menu" aria-expanded="false" onclick="document.body.classList.toggle(\'menu\')">☰</button>' +
      '<nav class="nav-links" aria-label="Primary">' +
        '<a href="/search/" data-t="nav_search"' + cur(active, 'search') + '>Search</a>' +
        '<a href="/courts/" data-t="nav_courts"' + cur(active, 'courts') + '>Courts</a>' +
        '<a href="/laws/" data-t="nav_laws"' + cur(active, 'laws') + '>Laws</a>' +
        '<a href="/#connect" class="nav-cta" data-t="nav_connect">Connect →</a>' +
        '<span class="langs" id="langs"></span>' +
      '</nav></div></header>';
  }
  function footHTML() {
    return '<footer class="foot"><div class="wrap"><div class="foot-grid">' +
      '<div><a class="brand" href="/"><span class="glyph">+</span> opencaselaw.ch</a>' +
        '<p class="foot-tag" style="margin-top:14px" data-t="foot_tag"></p>' +
        '<ul style="margin-top:14px"><li><a href="https://www.linkedin.com/company/opencaselaw-ch/" rel="noopener">LinkedIn</a></li></ul></div>' +
      '<div><h4 data-t="foot_browse">Browse</h4><ul>' +
        '<li><a href="/search/" data-t="nav_search">Search</a></li>' +
        '<li><a href="/courts/" data-t="nav_courts">Courts</a></li>' +
        '<li><a href="/laws/" data-t="nav_laws">Laws</a></li>' +
        '<li><a href="/scholarship/" data-t="foot_scholarship">Scholarship</a></li>' +
        '<li><a href="/coverage/" data-t="foot_coverage">Coverage</a></li>' +
        '<li><a href="/stats/" data-t="foot_stats">Statistics</a></li>' +
        '<li><a href="/posters/" data-t="foot_posters">Posters</a></li></ul></div>' +
      '<div><h4 data-t="foot_build">Build</h4><ul>' +
        '<li><a href="/mcp/" data-t="foot_mcp">MCP server</a></li>' +
        '<li><a href="/api/">REST API</a></li>' +
        '<li><a href="/cli/" data-t="foot_cli">Research CLI</a></li>' +
        '<li><a href="https://word.opencaselaw.ch/" data-t="foot_word">Word add-in (research)</a></li>' +
        '<li><a href="/citecheck/" data-t="foot_citecheck">citecheck (checks in Word)</a></li>' +
        '<li><a href="https://huggingface.co/datasets/voilaj/swiss-caselaw" rel="noopener">HuggingFace</a></li></ul></div>' +
      '<div><h4 data-t="foot_trust">Trust</h4><ul>' +
        '<li><a href="/integrity/" data-t="foot_integrity">Integrity</a></li>' +
        '<li><a href="/standards/" data-t="foot_standards">Standards</a></li>' +
        '<li><a href="/quality.html" data-t="nav_quality">Quality</a></li>' +
        '<li><a href="/methodology.html" data-t="foot_methodology">Methodology</a></li>' +
        '<li><a href="/ueber/" data-t="foot_about">About</a></li>' +
        '<li><a href="/vorschlag/" data-t="foot_suggest">Suggest something</a></li></ul></div>' +
      '</div><p class="foot-legal">© 2026 <a href="https://jonashertner.com">Jonas Hertner</a> / OpenCaseLaw · <span data-t="foot_legal"></span></p></div></footer>';
  }

  function applyI18n(root) {
    (root || document).querySelectorAll('[data-t]').forEach(function (el) {
      var v = t(el.dataset.t); if (/<[a-z]/i.test(v)) el.innerHTML = v; else el.textContent = v;
    });
    document.documentElement.lang = lang;
  }
  function swap(sel, html) {
    var ph = document.querySelector(sel); if (!ph) return;
    var box = document.createElement('div'); box.innerHTML = html;
    ph.replaceWith(box.firstElementChild);
  }
  var PAGE_LANGS = LANGS;
  function renderChrome(active) {
    swap('[data-nav]', navHTML(active));
    swap('[data-foot]', footHTML());
    var lw = document.getElementById('langs');
    // Each language is a page of its own where the page names one (hreflang); German, the
    // page itself, carries ?lang=de so the choice sticks. Otherwise the page is re-rendered by ?lang=.
    if (lw) lw.innerHTML = PAGE_LANGS.map(function (l) {
      var alt = document.querySelector('link[rel="alternate"][hreflang="' + l + '"]');
      var href;
      if (alt) {
        var a = new URL(alt.getAttribute('href'), location.href);
        href = a.pathname + (a.search || (l === 'de' ? '?lang=de' : '')) + location.hash;
      } else {
        var u = new URLSearchParams(location.search); u.set('lang', l);
        href = '?' + u.toString();
      }
      return '<a href="' + esc(href) + '" class="' + (l === lang ? 'on' : '') + '" hreflang="' + l + '">' + l + '</a>';
    }).join('');
  }
  function reveal() {
    if (!('IntersectionObserver' in window)) return;
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { rootMargin: '0px 0px -8% 0px' });
    document.querySelectorAll('.rv').forEach(function (el) { io.observe(el); });
  }

  window.OCL = {
    lang: lang, t: t, fmt: fmt, esc: esc, applyI18n: applyI18n,
    init: function (opts) {
      opts = opts || {};
      if (opts.i18n) {
        setDict(opts.i18n);
        // A page written in fewer languages offers only those; asked for another, it is
        // shown and tagged in German rather than German text under another language's tag.
        PAGE_LANGS = LANGS.filter(function (l) { return opts.i18n[l]; });
        if (PAGE_LANGS.indexOf(lang) < 0) { lang = 'de'; window.OCL.lang = lang; }
      }
      renderChrome(opts.active);
      applyI18n();
      reveal();
      if (opts.onReady) opts.onReady(window.OCL);
    }
  };

  // Site-wide notice banner (static/js/notice.js), one file for every page.
  var nt = document.createElement('script');
  nt.src = '/static/js/notice.js?v=1';
  document.head.appendChild(nt);
})();
