/* ============================================================================
   OpenCaseLaw — site-wide notice banner
   Self-contained: loaded by site.js on every page that uses it, and directly by
   the home page (which has its own chrome). Shown above the nav until closed;
   the close is remembered per notice via KEY, so a new notice needs a new KEY.
   ========================================================================= */
(function () {
  if (window.__oclNotice) return;
  window.__oclNotice = true;

  var KEY = 'ocl-notice-transfer-2027';
  try { if (localStorage.getItem(KEY)) return; } catch (e) {}

  // Text per language; rm (and anything else) falls back to German.
  var NB = '\u00a0';
  var TEXT = {
    de: {
      label: 'Hinweis', close: 'Hinweis schliessen',
      title: 'OpenCaseLaw wechselt an die ETH Zürich und die Universität Basel',
      body: [
        'Ab Januar 2027 übernimmt das ETH Center for Law &amp; Economics in Zusammenarbeit mit der Universität Basel ' +
          'den Betrieb von OpenCaseLaw. Die Plattform bleibt weiterhin kostenlos und offen zugänglich.',
        'Die Übergabe ist derzeit in Vorbereitung, weshalb es vorübergehend zu Einschränkungen kommen kann. ' +
          'Sobald der Wechsel abgeschlossen ist, informieren wir hier mit weiteren Details.'
      ]
    },
    fr: {
      label: 'Avis', close: 'Fermer l’avis',
      title: 'OpenCaseLaw passe à l’ETH Zurich et à l’Université de Bâle',
      body: [
        'Dès janvier 2027, l’ETH Center for Law &amp; Economics reprendra l’exploitation d’OpenCaseLaw ' +
          'en collaboration avec l’Université de Bâle. La plateforme reste gratuite et librement accessible.',
        'Le transfert est en cours de préparation' + NB + '; des restrictions temporaires sont donc possibles. ' +
          'Dès qu’il sera achevé, nous publierons ici plus de détails.'
      ]
    },
    it: {
      label: 'Avviso', close: 'Chiudi l’avviso',
      title: 'OpenCaseLaw passa al Politecnico federale di Zurigo (ETH) e all’Università di Basilea',
      body: [
        'Da gennaio 2027 l’ETH Center for Law &amp; Economics assume, in collaborazione con l’Università di Basilea, ' +
          'la gestione di OpenCaseLaw. La piattaforma rimane gratuita e liberamente accessibile.',
        'Il trasferimento è in fase di preparazione, per cui potrebbero verificarsi limitazioni temporanee. ' +
          'Non appena il passaggio sarà concluso, pubblicheremo qui ulteriori dettagli.'
      ]
    },
    en: {
      label: 'Notice', close: 'Close notice',
      title: 'OpenCaseLaw is moving to ETH Zurich and the University of Basel',
      body: [
        'From January 2027, the ETH Center for Law &amp; Economics, in collaboration with the University of Basel, ' +
          'will take over the operation of OpenCaseLaw. The platform will remain free and openly accessible.',
        'Preparations for the transfer are underway, so there may be temporary limitations. ' +
          'Once the transfer is complete, we will share further details here.'
      ]
    }
  };

  // Same order as site.js: a page written in one language, ?lang=, the last
  // choice, German. site.js has already settled it where it ran (OCL.lang).
  function pageLang() {
    if (window.OCL && window.OCL.lang) return window.OCL.lang;
    var pinned = document.documentElement.getAttribute('data-ocl-lang');
    if (pinned) return pinned;
    var qp = new URLSearchParams(location.search).get('lang');
    if (qp) return qp;
    try { return localStorage.getItem('lang') || 'de'; } catch (e) { return 'de'; }
  }

  var CSS =
    '.ocl-notice{background:var(--paper-2,#faf9f7);color:var(--t1,#101012);border-bottom:1px solid var(--line,rgba(11,11,12,.11));' +
      'font:14px/1.5 var(--f-sans,system-ui,sans-serif)}' +
    '.ocl-notice .ocl-notice-in{max-width:var(--maxw,1180px);margin:0 auto;padding:12px var(--gut,24px);display:flex;gap:16px;align-items:flex-start}' +
    '.ocl-notice-txt{flex:1}' +
    '.ocl-notice-txt p{margin:0}' +
    '.ocl-notice-txt p+p{margin-top:6px}' +
    '.ocl-notice button{flex:none;background:none;border:0;color:var(--t2,#56565c);font-size:20px;line-height:1;cursor:pointer;padding:2px 4px}' +
    '.ocl-notice button:hover{color:var(--t1,#101012)}';

  function show() {
    var lang = TEXT[pageLang()] ? pageLang() : 'de';
    var tx = TEXT[lang];
    var st = document.createElement('style');
    st.textContent = CSS;
    document.head.appendChild(st);

    var box = document.createElement('div');
    box.className = 'ocl-notice';
    box.setAttribute('role', 'region');
    box.setAttribute('aria-label', tx.label);
    box.setAttribute('lang', lang);
    box.innerHTML = '<div class="ocl-notice-in"><div class="ocl-notice-txt">' +
      '<p><strong>' + tx.title + '</strong></p><p>' + tx.body.join('</p><p>') + '</p></div>' +
      '<button type="button" aria-label="' + tx.close + '">×</button></div>';
    box.querySelector('button').addEventListener('click', function () {
      try { localStorage.setItem(KEY, '1'); } catch (e) {}
      box.remove();
    });

    // After the skip link, so it stays the first thing a keyboard user reaches.
    var skip = document.body.querySelector(':scope > .skip');
    document.body.insertBefore(box, skip ? skip.nextSibling : document.body.firstChild);
  }

  if (document.body) show();
  else document.addEventListener('DOMContentLoaded', show);
})();
