/* Horaires hebdomadaires en Europe/Paris, même depuis un autre fuseau.
   Une journée inconnue ne donne jamais un statut ouvert. */
(() => {
  "use strict";
  const semaine = 7 * 1440;
  const jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
  const formatParis = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris", weekday: "long", hour: "2-digit",
    minute: "2-digit", hourCycle: "h23"
  });
  const minute = (h) => Number(h.slice(0, 2)) * 60 + Number(h.slice(3, 5));
  function instantParis(date) {
    const valeurs = Object.fromEntries(formatParis.formatToParts(date).map(p => [p.type, p.value]));
    return { jour: jours.indexOf(valeurs.weekday), minute: Number(valeurs.hour) * 60 + Number(valeurs.minute) };
  }
  function heure(m) {
    m = (m % 1440 + 1440) % 1440;
    return Math.floor(m / 60) + "h" + (m % 60 ? String(m % 60).padStart(2, "0") : "");
  }
  function moment(m, maintenant) {
    const ecart = Math.floor(m / 1440) - Math.floor(maintenant / 1440);
    if (ecart === 0) return "à " + heure(m);
    if (ecart === 1) return "demain à " + heure(m);
    return jours[(Math.floor(m / 1440) % 7 + 7) % 7] + (ecart >= 7 ? " prochain" : "") + " à " + heure(m);
  }
  function calculerStatut(horaires, confirme, date) {
    const paris = instantParis(date);
    const resultat = (etat, texte) => ({ jour: paris.jour, etat, texte });
    if (!confirme || !Array.isArray(horaires) || horaires.length !== 7 || horaires.some(j => !Array.isArray(j))) {
      return resultat("inconnu", "Horaires à confirmer");
    }
    const intervalles = [];
    horaires.forEach((creneaux, jour) => creneaux.forEach(([a, b]) => {
      for (const decalage of [-semaine, 0, semaine, 2 * semaine]) {
        intervalles.push([jour * 1440 + minute(a) + decalage, jour * 1440 + minute(b) + decalage]);
      }
    }));
    if (!intervalles.length) return resultat("ferme", "Fermé · aucune ouverture renseignée");
    intervalles.sort((a, b) => a[0] - b[0]);
    const joints = [];
    for (const i of intervalles) {
      const precedent = joints[joints.length - 1];
      if (precedent && i[0] <= precedent[1]) precedent[1] = Math.max(precedent[1], i[1]);
      else joints.push([...i]);
    }
    const maintenant = paris.jour * 1440 + paris.minute;
    const ouvert = joints.find(([a, b]) => a <= maintenant && maintenant < b);
    if (ouvert) {
      if (ouvert[1] - ouvert[0] >= semaine) return resultat("ouvert", "Ouvert 24h/24");
      const fin = moment(ouvert[1], maintenant);
      return resultat("ouvert", "Ouvert jusqu’à " + fin.replace(/^à /, ""));
    }
    const prochain = joints.find(([a]) => a > maintenant);
    return resultat("ferme", prochain ? "Fermé · rouvre " + moment(prochain[0], maintenant) : "Fermé");
  }
  const badge = document.querySelector("#statut-ouverture");
  function actualiser() {
    if (!badge) return;
    let horaires = null;
    try { horaires = JSON.parse(badge.dataset.horaires); } catch (_) {}
    const resultat = calculerStatut(horaires, badge.dataset.confirme === "true", new Date());
    if (badge.textContent !== resultat.texte) badge.textContent = resultat.texte;
    badge.dataset.etat = resultat.etat;
    document.querySelectorAll("tr[data-jour]").forEach(ligne => {
      const actif = Number(ligne.dataset.jour) === resultat.jour;
      ligne.classList.toggle("aujourdhui", actif);
      if (actif) ligne.setAttribute("aria-current", "date");
      else ligne.removeAttribute("aria-current");
    });
  }
  actualiser();
  if (badge) {
    window.setInterval(actualiser, 15000);
    document.addEventListener("visibilitychange", actualiser);
  }
  // Testable indépendamment de la page, sans service tiers.
  window.MaquetteHoraires = Object.freeze({ calculerStatut });
  const dialogue = document.querySelector("#visionneuse");
  if (dialogue && typeof dialogue.showModal === "function") {
    const grande = dialogue.querySelector("img");
    const legende = dialogue.querySelector(".visionneuse-legende");
    let dernierLien;
    document.querySelectorAll(".agrandir").forEach(lien => {
      lien.addEventListener("click", ev => {
        if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
        ev.preventDefault();
        dernierLien = lien;
        grande.src = lien.href;
        grande.alt = lien.querySelector("img").alt;
        legende.textContent = lien.dataset.legende || "";
        dialogue.showModal();
      });
    });
    dialogue.querySelector("button").addEventListener("click", () => dialogue.close());
    dialogue.addEventListener("click", ev => { if (ev.target === dialogue) dialogue.close(); });
    dialogue.addEventListener("close", () => {
      grande.removeAttribute("src");
      grande.alt = "";
      legende.textContent = "";
      if (dernierLien) dernierLien.focus();
    });
  }
})();
