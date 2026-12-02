/* Écran du poste de stock.
   Interroge /api/etat chaque seconde et redessine l'écran quand l'état change. */

let derniereVersion = -1;
let derniereAlertes = "";
let mode = null;                       // "ENTREE" ou "SORTIE", choisi par l'employé
const zone = document.getElementById("app");
const zoneAlertes = document.getElementById("alertes");

function esc(s) {
  return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
  });
}

/* ---------- Étapes : badge -> pièce -> quantité ---------- */
function etapes(n) {
  const noms = ["Badge employé", "Tag de la pièce", "Quantité"];
  return '<ol class="stepper">' + noms.map(function (nom, i) {
    const k = i + 1;
    const cls = k < n ? "done" : (k === n ? "current" : "");
    return '<li class="' + cls + '"><span class="step-dot">' + (k < n ? "&#10003;" : k) + '</span>' + nom + '</li>';
  }).join("") + '</ol>';
}

/* ---------- Panneau des alertes de stock ---------- */
function rendreAlertes(liste) {
  const cle = JSON.stringify(liste);
  if (cle === derniereAlertes) return;          // rien n'a changé : on ne redessine pas
  derniereAlertes = cle;

  let h = '<section class="panel"><div class="panel-head"><h2>Produits sous le seuil</h2>' +
          '<span class="badge ' + (liste.length ? "bad" : "ok") + '">' + liste.length + '</span></div>';
  if (!liste.length) {
    h += '<div class="panel-body muted">Tous les produits sont au-dessus de leur seuil minimum.</div>';
  } else {
    h += '<ul class="alert-list">' + liste.map(function (a) {
      return '<li><div><div class="al-title">' + esc(a.titre) + '</div><div class="muted small">' + esc(a.ref) + '</div></div>' +
             '<div class="al-stock"><strong>' + esc(a.stock) + '</strong><span class="muted small"> / seuil ' + esc(a.seuil) + '</span></div></li>';
    }).join("") + '</ul>';
  }
  zoneAlertes.innerHTML = h + '</section>';
}

/* ---------- Écran principal ---------- */
function rendre(e) {
  const etape = !e.employe ? 1 : (!e.produit ? 2 : 3);
  let h = etapes(etape);

  if (e.message && e.message.texte) {
    const t = e.message.type === "warning" ? "warn" : "info";
    h += '<div class="notice ' + t + '">' + esc(e.message.texte) + '</div>';
  }

  /* 1) En attente du badge */
  if (!e.employe) {
    h += '<section class="panel"><div class="wait"><div class="scan-ring"></div>' +
         '<h2>Passez votre badge</h2>' +
         '<p class="muted" style="margin:0">Identifiez-vous avec votre tag NFC pour ajouter ou retirer des pièces.</p></div></section>';
    zone.innerHTML = h;
    return;
  }

  /* 2) Employé identifié */
  h += '<div class="user-row"><div><div class="muted small">Session ouverte</div>' +
       '<div class="user-name">' + esc(e.employe.nom) + '</div></div>' +
       '<button class="btn btn-ghost" onclick="deconnexion()">Fermer la session</button></div>';

  if (e.resultat) {
    const r = e.resultat;
    const entree = r.type === "ENTREE";
    h += '<div class="result ' + (entree ? "in" : "out") + '">' +
         '<div class="result-title">' + (entree ? "Entrée enregistrée" : "Sortie enregistrée") + '</div>' +
         '<div>' + esc(r.quantite) + ' ' + esc(r.unite) + ' &middot; ' + esc(r.titre) + ' <span class="muted">(' + esc(r.ref) + ')</span></div>' +
         '<div class="result-stock">' + esc(r.avant) + '<span class="arrow">&rarr;</span>' + esc(r.apres) + '</div>' +
         '<div class="muted small">Enregistré par ' + esc(r.employe) + ' à ' + esc(r.heure) + '</div></div>';
    if (r.alerte) {
      h += '<div class="notice bad pulse"><div><strong>Alerte stock</strong> : ' +
           (r.franchi ? "le seuil minimum vient d'être franchi" : "le stock est toujours sous le seuil") +
           ' pour ' + esc(r.titre) + ' (stock ' + esc(r.apres) + ', seuil ' + esc(r.seuil) + ').</div></div>';
    }
  }

  /* 3) Pièce scannée : choix ajouter / retirer + quantité */
  if (e.produit) {
    const p = e.produit;
    const bas = p.stock <= p.seuil;
    mode = null;
    h += '<section class="panel"><div class="panel-body">' +
         '<div class="prod-head"><div><h2>' + esc(p.titre) + '</h2>' +
         '<div class="muted">' + esc(p.ref) + (p.position ? ' &middot; Position ' + esc(p.position) : '') + '</div></div>' +
         (bas ? '<span class="badge bad">Sous le seuil</span>' : '<span class="badge ok">Stock suffisant</span>') + '</div>' +

         '<div class="metrics">' +
         '<div class="metric"><span class="metric-val">' + esc(p.stock) + '<small>' + esc(p.unite) + '</small></span><span class="metric-lab">En stock</span></div>' +
         '<div class="metric"><span class="metric-val">' + esc(p.seuil) + '</span><span class="metric-lab">Seuil minimum</span></div></div>' +

         '<div class="seg">' +
         '<button id="b-ENTREE" class="seg-btn in" onclick="choisir(\'ENTREE\')">Ajouter</button>' +
         '<button id="b-SORTIE" class="seg-btn out" onclick="choisir(\'SORTIE\')">Retirer</button></div>' +

         '<label for="qte">Quantité</label>' +
         '<div class="qty"><button type="button" onclick="ajuster(-1)" aria-label="Diminuer">&minus;</button>' +
         '<input id="qte" type="number" min="1" value="1">' +
         '<button type="button" onclick="ajuster(1)" aria-label="Augmenter">+</button></div>' +

         '<div id="erreur" class="field-error"></div>' +
         '<div class="actions"><button class="btn btn-primary btn-lg" onclick="valider()">Valider</button>' +
         '<button class="btn btn-ghost btn-lg" onclick="annuler()">Annuler</button></div>' +
         '</div></section>';
  } else {
    h += '<section class="panel"><div class="wait" style="padding:36px 24px"><h2 style="font-size:1.3rem">Passez le tag d\'une pièce</h2></div></section>';
  }
  zone.innerHTML = h;
}

/* ---------- Actions de l'employé ---------- */
function choisir(m) {
  mode = m;
  document.getElementById("b-ENTREE").classList.toggle("active", m === "ENTREE");
  document.getElementById("b-SORTIE").classList.toggle("active", m === "SORTIE");
  document.getElementById("erreur").textContent = "";
}

function ajuster(delta) {
  const champ = document.getElementById("qte");
  champ.value = Math.max(1, (parseInt(champ.value, 10) || 1) + delta);
}

async function valider() {
  const err = document.getElementById("erreur");
  if (!mode) { err.textContent = "Choisissez d'abord Ajouter ou Retirer."; return; }
  const r = await fetch("/api/mouvement", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({type: mode, quantite: document.getElementById("qte").value})
  });
  const d = await r.json();
  if (!r.ok) { err.textContent = d.message || "Une erreur est survenue."; return; }
  sonder();
}
async function annuler() { await fetch("/api/annuler", {method: "POST"}); sonder(); }
async function deconnexion() { await fetch("/api/deconnexion", {method: "POST"}); sonder(); }

/* ---------- Boucle d'actualisation ---------- */
async function sonder() {
  try {
    const r = await fetch("/api/etat");
    const e = await r.json();
    if (e.version !== derniereVersion) { derniereVersion = e.version; rendre(e); }
    rendreAlertes(e.alertes || []);
  } catch (x) { /* serveur injoignable : on réessaie à la prochaine seconde */ }
}
setInterval(sonder, 1000);
sonder();
