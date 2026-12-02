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
  if (!zoneAlertes) return;                     // écran d'accueil : pas d'informations de stock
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
  /* 1) Écran d'accueil : seulement la carte du badge (la page se recharge dès qu'un badge passe) */
  if (!e.employe) {
    let h = '<section class="panel"><div class="wait"><div class="scan-ring"></div>' +
            '<h2>Passez votre badge</h2>' +
            '<p class="muted" style="margin:0">Identifiez-vous avec votre badge NFC pour ouvrir l\'interface.</p></div></section>';
    if (e.message && e.message.texte) {
      h += '<div class="lock-msg">' + esc(e.message.texte) + '</div>';
    }
    zone.innerHTML = h;
    return;
  }

  const etape = !e.produit ? 2 : 3;
  let h = etapes(etape);

  if (e.message && e.message.texte) {
    const t = e.message.type === "warning" ? "warn" : "info";
    h += '<div class="notice ' + t + '">' + esc(e.message.texte) + '</div>';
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

  /* 3 bis) Tag inconnu : proposer d'enregistrer le nouveau produit */
  if (e.nouveau) {
    h += rendreNouveau(e.nouveau);
    zone.innerHTML = h;
    return;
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
    h += ecranAttentePiece();
  }
  zone.innerHTML = h;
}

/* ---------- Attente du tag d'une pièce ---------- */
function ecranAttentePiece() {
  /* Illustration : étiquette RFID avec ondes animées au-dessus du lecteur */
  const visuel =
    '<div class="tag-visual" aria-hidden="true">' +
      '<svg viewBox="0 0 200 200" class="tag-svg">' +
        '<path class="wave w3" d="M58 52 A70 70 0 0 1 142 52"/>' +
        '<path class="wave w2" d="M72 68 A48 48 0 0 1 128 68"/>' +
        '<path class="wave w1" d="M86 84 A26 26 0 0 1 114 84"/>' +
        '<rect class="tag-card" x="50" y="100" width="100" height="66" rx="12"/>' +
        '<rect class="tag-chip" x="64" y="118" width="26" height="22" rx="4"/>' +
        '<path class="tag-chip-lines" d="M64 125h26M64 133h26M77 118v22"/>' +
        '<rect class="tag-line" x="100" y="120" width="36" height="6" rx="3"/>' +
        '<rect class="tag-line short" x="100" y="132" width="24" height="6" rx="3"/>' +
        '<circle class="tag-dot" cx="136" cy="152" r="5"/>' +
      '</svg>' +
      '<div class="reader-base"></div>' +
    '</div>';

  const etape = function (cls, titre, texte) {
    return '<div class="hint ' + cls + '"><div class="hint-bar"></div><div><div class="hint-title">' + titre +
           '</div><div class="muted small">' + texte + '</div></div></div>';
  };

  return '<section class="panel scan-card"><div class="scan-card-body">' + visuel +
         '<div class="scan-copy">' +
           '<span class="ready-pill"><span class="ready-dot"></span>Lecteur prêt</span>' +
           '<h2>Passez le tag d\'une pièce</h2>' +
           '<p class="muted">Approchez l\'étiquette RFID du produit du lecteur. ' +
           'Sa fiche s\'ouvre aussitôt avec le stock et le seuil minimum.</p>' +
           '<div class="hints">' +
             etape("in", "Ajouter", "Entrée de stock après une livraison") +
             etape("out", "Retirer", "Sortie de stock pour un besoin") +
             etape("new", "Tag inconnu", "Créez le produit et choisissez son emplacement") +
           '</div>' +
         '</div></div></section>';
}

/* ---------- Nouveau produit (tag absent de la base) ---------- */
function rendreNouveau(n) {
  const libres = n.emplacements || [];
  let h = '<section class="panel"><div class="panel-body">' +
          '<div class="prod-head"><div><h2>Nouveau produit détecté</h2>' +
          '<div class="muted">Le tag <strong class="num">' + esc(n.uid) + '</strong> n\'est pas enregistré dans la base de données.</div></div>' +
          '<span class="badge warn">Inconnu</span></div>';

  /* Question : voulez-vous l'ajouter ? */
  h += '<div id="nv-question"><p style="margin-top:0">Voulez-vous saisir ses informations pour l\'ajouter au stock ?</p>' +
       '<div class="actions"><button class="btn btn-primary btn-lg" onclick="ouvrirFormulaireNouveau()">Oui, ajouter ce produit</button>' +
       '<button class="btn btn-ghost btn-lg" onclick="annuler()">Non</button></div></div>';

  /* Formulaire (caché tant que l'employé n'a pas dit oui) */
  h += '<div id="nv-form" hidden>' +
       '<div class="form-grid">' +
       '<div><label for="nv-ref">Référence *</label><input id="nv-ref" maxlength="50" required></div>' +
       '<div><label for="nv-titre">Désignation *</label><input id="nv-titre" maxlength="150" required></div>' +
       '<div><label for="nv-unite">Unité</label><input id="nv-unite" maxlength="20" placeholder="pcs, m, ..."></div>' +
       '<div><label for="nv-qte">Quantité initiale</label><input id="nv-qte" type="number" min="0" value="0"></div>' +
       '<div><label for="nv-seuil">Seuil minimum</label><input id="nv-seuil" type="number" min="0" value="0"></div>' +
       '<div><label for="nv-pos">Emplacement libre (ligne,colonne)</label>';
  if (libres.length) {
    h += '<select id="nv-pos">' + libres.map(function (p) {
      return '<option value="' + esc(p) + '">' + esc(p) + '</option>';
    }).join("") + '</select>';
  } else {
    h += '<div class="field-error">Aucun emplacement libre dans le magasin.</div>';
  }
  h += '</div></div>' +
       '<div id="erreur" class="field-error" style="margin-top:14px"></div>' +
       '<div class="actions"><button class="btn btn-primary btn-lg" onclick="enregistrerNouveau()"' + (libres.length ? '' : ' disabled') + '>Enregistrer le produit</button>' +
       '<button class="btn btn-ghost btn-lg" onclick="annuler()">Annuler</button></div></div>';

  return h + '</div></section>';
}

function ouvrirFormulaireNouveau() {
  document.getElementById("nv-question").hidden = true;
  document.getElementById("nv-form").hidden = false;
  document.getElementById("nv-ref").focus();
}

async function enregistrerNouveau() {
  const err = document.getElementById("erreur");
  const v = function (id) { const c = document.getElementById(id); return c ? c.value.trim() : ""; };
  if (!v("nv-ref") || !v("nv-titre")) { err.textContent = "La référence et la désignation sont obligatoires."; return; }
  const r = await fetch("/api/nouveau_produit", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ref: v("nv-ref"), titre: v("nv-titre"), unite: v("nv-unite"),
                          quantite: v("nv-qte"), seuil: v("nv-seuil"), position: v("nv-pos")})
  });
  const d = await r.json();
  if (!r.ok) {
    err.textContent = d.message || "Une erreur est survenue.";
    const sel = document.getElementById("nv-pos");
    if (sel && d.emplacements) {      /* emplacement pris entre-temps : liste mise à jour */
      sel.innerHTML = d.emplacements.map(function (p) {
        return '<option value="' + esc(p) + '">' + esc(p) + '</option>';
      }).join("");
    }
    return;
  }
  sonder();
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
/* Bandeau d'erreur affiché au-dessus du poste (base ou serveur injoignable) */
const accueil = zone.classList.contains("lock-card");
const bandeau = document.createElement("div");
if (accueil) zone.after(bandeau);                       // accueil : discret, sous la carte du badge
else zone.parentNode.parentNode.insertBefore(bandeau, zone.parentNode);
function erreurSysteme(texte) {
  if (accueil) {
    bandeau.innerHTML = texte ? '<div class="lock-error"><span class="lock-error-dot"></span>' + esc(texte) + '</div>' : "";
    return;
  }
  bandeau.innerHTML = texte
    ? '<div class="notice bad"><div><strong>Problème de connexion</strong> : ' + esc(texte) + '</div></div>'
    : "";
}

/* Horloge de l'écran d'accueil */
const horloge = document.getElementById("horloge");
function majHorloge() {
  if (!horloge) return;
  const d = new Date();
  horloge.innerHTML = '<span class="lock-time">' + d.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit"}) +
    '</span><span class="lock-date">' + d.toLocaleDateString("fr-FR", {weekday: "long", day: "numeric", month: "long"}) + '</span>';
}
majHorloge();
setInterval(majHorloge, 10000);

async function sonder() {
  try {
    const r = await fetch("/api/etat");
    const e = await r.json();
    if (e.version !== derniereVersion) { derniereVersion = e.version; rendre(e); }
    rendreAlertes(e.alertes || []);
    erreurSysteme(!e.erreur ? "" : accueil ? "Base de données non connectée"
                  : "base de données injoignable. Vérifiez que le serveur MySQL est démarré " +
                    "et que les paramètres DB_ du fichier .env sont corrects. (" + e.erreur + ")");
  } catch (x) {
    erreurSysteme(accueil ? "Serveur injoignable"
                          : "le serveur ne répond pas. Vérifiez que « python app.py » tourne toujours.");
  }
}
setInterval(sonder, 1000);
sonder();
