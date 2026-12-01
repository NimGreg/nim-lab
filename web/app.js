/**
 * NIM Lab — logique de la page.
 *
 * Tout passe par le serveur local : la clé API n'arrive jamais ici, et aucun
 * appel ne sort vers un autre domaine. Les flux (progression d'un run, réponses
 * du chat) sont lus avec fetch + ReadableStream, parce qu'EventSource ne permet
 * pas d'envoyer l'en-tête X-NIMLab-Client exigé par le serveur.
 */
(function () {
  "use strict";

  const EN_TETE = { "X-NIMLab-Client": "1" };
  const PREFS = "nimlab.prefs.v1";
  const CLE_JETON = "nimlab.jeton.v1";
  const SAISIE_MANUELLE = "__saisie__";

  const etat = {
    reglages: {},
    cle: {},
    modeles: [],
    resultats: new Map(), // id -> résultat
    selection: new Set(),
    categories: new Map(), // id -> "chat" | "other" (reclassement manuel)
    derniersOk: [],
    modelesManuels: [], // identifiants saisis à la main
    modeleChoisi: "", // modèle explicitement choisi par l'utilisateur
    run: null,
    runCourant: null,
    fluxRun: null,
    tri: { colonne: "id", croissant: true },
    chat: {
      messages: [],
      enCours: false,
      controleur: null,
      dernierePrompt: null,
    },
    contextes: { chat: null, comp: null }, // page lue, par onglet
    limiteur: null,
    runs: [],
    comparaison: {
      selection: new Set(),
      enCours: false,
      controleurs: [],
      prompt: "",
      resultats: [],
    },
  };

  const $ = (id) => document.getElementById(id);
  const texte = (value) => (value == null ? "" : String(value));
  const t = (cle, params) => window.I18N.t(cle, params);
  const existe = (cle) => window.I18N.existe(cle);

  /* Textes ecrits par le JS : on retient de quoi les reecrire quand la langue
   * change, puisque le balisage `data-i18n` ne couvre que le HTML statique. */
  const rendus = new Map();

  function poser(id, rendu) {
    rendus.set(id, rendu);
    const noeud = $(id);
    if (noeud) noeud.textContent = rendu();
  }

  /** Libelle d'un verdict : la cle du code, le libelle du serveur en repli. */
  function libelleVerdict(objet) {
    if (!objet) return "";
    if (objet.verdict && existe("verdict." + objet.verdict)) return t("verdict." + objet.verdict);
    return texte(objet.label);
  }

  /** Libelle du verdict d'un test d'outil, meme principe. */
  function libelleOutil(outil) {
    if (!outil) return "";
    if (outil.verdict && existe("outil.verdict." + outil.verdict)) {
      return t("outil.verdict." + outil.verdict);
    }
    return texte(outil.label);
  }

  /**
   * Message d'un objet venu du serveur. Traduit s'il porte un code ; laisse tel
   * quel sinon, parce que le texte vient alors de NIM et n'est pas a nous.
   */
  function messageServeur(objet) {
    if (!objet) return "";
    const code = objet.message_code;
    if (code && existe("msg." + code)) {
      return t("msg." + code, {
        statut: objet.status,
        secondes: objet.retry_after == null ? "" : Math.round(objet.retry_after),
        extrait: objet.extrait || "",
        nom: objet.name || "",
      });
    }
    return texte(objet.message);
  }

  /** Message d'une erreur de l'API locale : par code quand on le connait. */
  function messageApi(err) {
    if (!err) return t("erreur.inconnue");
    if (err.code && existe("erreur." + err.code)) {
      return t("erreur." + err.code, err.valeurs);
    }
    return err.message || t("erreur.inconnue");
  }

  /** Raison du classement d'un modele, traduite par son code. */
  function raisonModele(ligne) {
    if (ligne.reason_code && existe("raison." + ligne.reason_code)) {
      return t("raison." + ligne.reason_code);
    }
    return texte(ligne.reason);
  }

  function libelleFamille(famille) {
    if (famille && existe("famille." + famille)) return t("famille." + famille);
    return famille || t("famille.autre");
  }

  /** `finish_reason` : traduit quand c'est l'un de nos codes, brut sinon. */
  function libelleFin(raison) {
    if (raison && existe("fin." + raison)) return t("fin." + raison);
    return texte(raison);
  }

  // ------------------------------------------------------------- préférences #

  function chargerPrefs() {
    try {
      const brut = localStorage.getItem(PREFS);
      return brut ? JSON.parse(brut) : {};
    } catch (err) {
      return {};
    }
  }

  function sauverPrefs(patch) {
    try {
      const actuel = chargerPrefs();
      localStorage.setItem(PREFS, JSON.stringify(Object.assign(actuel, patch)));
    } catch (err) {
      /* stockage indisponible : sans conséquence */
    }
  }

  // ----------------------------------------------------------------- réseau #

  /**
   * Jeton d'accès d'un serveur distant. Il arrive une fois dans l'URL
   * (`?token=…`), est rangé dans ce navigateur, puis retiré de la barre
   * d'adresse pour ne pas traîner dans l'historique ni dans un partage de lien.
   */
  function lireJeton() {
    let params;
    try {
      params = new URLSearchParams(window.location.search);
    } catch (err) {
      return "";
    }
    const depuisUrl = (params.get("token") || "").trim();
    if (depuisUrl) {
      try {
        window.localStorage.setItem(CLE_JETON, depuisUrl);
      } catch (err) {
        /* stockage indisponible : le jeton vaudra pour cette page seulement */
      }
      params.delete("token");
      const reste = params.toString();
      try {
        window.history.replaceState(
          null,
          "",
          window.location.pathname + (reste ? "?" + reste : "")
        );
      } catch (err) {
        /* sans effet si l'historique est verrouillé */
      }
      return depuisUrl;
    }
    try {
      return window.localStorage.getItem(CLE_JETON) || "";
    } catch (err) {
      return "";
    }
  }

  async function api(chemin, options) {
    const config = Object.assign({ headers: {} }, options || {});
    config.headers = Object.assign({}, EN_TETE, config.headers);
    if (config.body !== undefined && typeof config.body !== "string") {
      config.headers["Content-Type"] = "application/json";
      config.body = JSON.stringify(config.body);
    }
    const reponse = await fetch(chemin, config);
    const type = reponse.headers.get("Content-Type") || "";
    if (!type.includes("application/json")) {
      if (!reponse.ok) throw new Error(t("erreur.http", { statut: reponse.status }));
      return null;
    }
    const donnees = await reponse.json();
    if (!reponse.ok) {
      const message = (donnees && donnees.error && donnees.error.message) || t("erreur.inconnue");
      const erreur = new Error(message);
      erreur.code = donnees && donnees.error && donnees.error.code;
      erreur.valeurs = (donnees && donnees.error && donnees.error.values) || null;
      erreur.statut = reponse.status;
      throw erreur;
    }
    return donnees;
  }

  /** Lit un flux SSE renvoyé par le serveur local. */
  async function lireFlux(reponse, surEvenement) {
    if (!reponse.body) throw new Error(t("flux.indisponible"));
    const lecteur = reponse.body.getReader();
    const decodeur = new TextDecoder();
    let tampon = "";
    for (;;) {
      const { done, value } = await lecteur.read();
      if (done) break;
      tampon += decodeur.decode(value, { stream: true });
      let coupure = tampon.indexOf("\n\n");
      while (coupure >= 0) {
        const bloc = tampon.slice(0, coupure);
        tampon = tampon.slice(coupure + 2);
        bloc.split("\n").forEach(function (ligne) {
          if (!ligne.startsWith("data:")) return;
          try {
            surEvenement(JSON.parse(ligne.slice(5).trim()));
          } catch (err) {
            /* événement illisible : ignoré */
          }
        });
        coupure = tampon.indexOf("\n\n");
      }
    }
  }

  // --------------------------------------------------------------- messages #

  function afficherMessage(noeud, contenu, genre) {
    if (!contenu) {
      noeud.hidden = true;
      noeud.textContent = "";
      return;
    }
    noeud.hidden = false;
    noeud.textContent = contenu;
    noeud.className = "message message--" + (genre || "erreur");
  }

  // ----------------------------------------------------------------- entête #

  function majEntete() {
    const amont = $("puce-amont");
    const reglages = etat.reglages || {};
    amont.textContent =
      t("puce.relais") + (reglages.is_real_nim ? "NVIDIA NIM" : reglages.upstream_base || "?");
    // Un relais personnalisé (NIM auto-hébergé) n'est pas une anomalie ; seul un
    // relais vers la machine même signale un faux serveur de test.
    amont.className = "puce" + (reglages.relais_local ? " puce--alerte" : "");
    amont.title = t("puce.relais.titre", { base: texte(reglages.upstream_base) });

    const cle = $("puce-cle");
    if (etat.cle.key_set) {
      cle.textContent = t("puce.cle.definie", { indice: texte(etat.cle.key_hint) });
      cle.className = "puce puce--ok";
      const source = etat.cle.key_source;
      cle.title = t("puce.cle.source", {
        source: source && existe("source." + source) ? t("source." + source) : t("source.inconnue"),
      });
    } else {
      cle.textContent = t("puce.cle.absente");
      cle.className = "puce puce--erreur";
      cle.title = t("puce.cle.absente.titre");
    }
    $("bouton-catalogue").disabled = !etat.cle.key_set;
  }

  /** Affiche la case « se souvenir » seulement là où le chiffrement système existe. */
  function majMemorisation() {
    const bloc = $("bloc-memoriser");
    const possible = Boolean(etat.cle.storage_available);
    bloc.hidden = !possible && !etat.cle.key_stored;
    if (!possible) {
      $("memoriser-cle").checked = false;
      $("memoriser-cle").disabled = true;
      const code = etat.cle.storage_reason_code;
      $("texte-memoriser").textContent =
        code && existe("msg." + code)
          ? t("msg." + code)
          : etat.cle.storage_reason || t("cle.stockage.indisponible");
      return;
    }
    $("memoriser-cle").disabled = false;
    $("memoriser-cle").checked = Boolean(etat.cle.key_stored);
    $("texte-memoriser").textContent = etat.cle.key_stored
      ? t("cle.memorisee")
      : t("cle.memoriser.long");
    bloc.title = etat.cle.storage_path ? t("cle.fichier", { chemin: etat.cle.storage_path }) : "";
  }

  function majLimiteur(limiteur) {
    if (!limiteur) return;
    etat.limiteur = limiteur;
    const puce = $("puce-debit");
    const budget = limiteur.rpm;
    puce.textContent = t("debit.format", {
      envoyees: limiteur.sent_last_window,
      budget: budget,
    });
    const charge = budget ? limiteur.sent_last_window / budget : 0;
    puce.className = "puce" + (charge >= 1 ? " puce--erreur" : charge >= 0.8 ? " puce--alerte" : "");
    let detail = t("debit.detail", { actifs: limiteur.active, attente: limiteur.queued });
    if (limiteur.paused_for > 0) detail += t("debit.pause", { secondes: limiteur.paused_for });
    puce.title = detail;
  }

  // ------------------------------------------------------------------- état #

  async function rafraichirEtat() {
    const donnees = await api("/api/state");
    etat.reglages = donnees.settings;
    etat.cle = donnees.key;
    etat.derniersOk = donnees.last_ok || [];
    majEntete();
    majMemorisation();
    majLimiteur(donnees.limiter);
    const invite = texte(donnees.probe_prompt);
    poser("aide-prompt", () => t("prompt.test", { prompt: invite }));
    $("reglage-concurrence").value = donnees.settings.concurrency;
    $("reglage-rpm").value = donnees.settings.rpm;
    $("reglage-delai").value = donnees.settings.probe_timeout;
    // 0 côté serveur = sans plafond : le champ reste vide.
    $("reglage-max-tokens").value = donnees.settings.probe_max_tokens || "";
    etat.runs = donnees.runs || [];
    afficherRuns(etat.runs);
    majSelecteurChat();
    if (donnees.active_run) {
      etat.runCourant = donnees.active_run;
      suivreRun(donnees.active_run.id);
    }
    return donnees;
  }

  // -------------------------------------------------------------------- clé #

  async function definirCle(evenement) {
    evenement.preventDefault();
    const champ = $("saisie-cle");
    const valeur = champ.value.trim();
    if (!valeur) {
      afficherMessage($("message-cle"), t("cle.saisissez"), "alerte");
      return;
    }
    try {
      const memoriser = $("memoriser-cle").checked;
      const reponse = await api("/api/key", {
        method: "POST",
        body: { key: valeur, remember: memoriser },
      });
      etat.cle = reponse.key;
      champ.value = "";
      majEntete();
      majMemorisation();
      if (reponse.warning) {
        afficherMessage(
          $("message-cle"),
          t("cle.avertissement", { avertissement: reponse.warning }),
          "alerte"
        );
      } else {
        afficherMessage(
          $("message-cle"),
          t("cle.enregistree", { indice: etat.cle.key_hint }) +
            (etat.cle.key_stored ? t("cle.enregistree.memorisee") : ""),
          "ok"
        );
      }
    } catch (err) {
      afficherMessage($("message-cle"), t("cle.refusee", { erreur: messageApi(err) }));
    }
  }

  async function oublierCle() {
    const memorisee = Boolean(etat.cle.key_stored);
    const reponse = await api("/api/key", { method: "DELETE" });
    etat.cle = reponse.key;
    majEntete();
    majMemorisation();
    afficherMessage(
      $("message-cle"),
      memorisee ? t("cle.oubliee.fichier") : t("cle.oubliee"),
      "ok"
    );
  }

  // --------------------------------------------------------------- onglets #

  function activerOnglet(id) {
    const onglets = Array.from(document.querySelectorAll('[role="tab"]'));
    onglets.forEach(function (onglet) {
      const actif = onglet.id === id;
      onglet.setAttribute("aria-selected", actif ? "true" : "false");
      onglet.tabIndex = actif ? 0 : -1;
      const vue = $(onglet.getAttribute("aria-controls"));
      if (!vue) return;
      // `hidden="until-found"` plutôt que `hidden` : la recherche dans la page
      // (Ctrl+F) retrouve le contenu des autres onglets et les rouvre.
      if (actif) vue.removeAttribute("hidden");
      else vue.setAttribute("hidden", "until-found");
    });
    $("bloc-cle").hidden = id === "onglet-historique" && etat.cle.key_set;
  }

  /** Ctrl+F a trouvé du texte dans un onglet caché : on bascule dessus. */
  function suivreRechercheDansLaPage(evenement) {
    const panneau = evenement.target.closest('[role="tabpanel"]');
    if (!panneau) return;
    const onglet = document.querySelector('[aria-controls="' + panneau.id + '"]');
    if (onglet && onglet.getAttribute("aria-selected") !== "true") activerOnglet(onglet.id);
  }

  function naviguerOnglets(evenement) {
    const onglets = Array.from(document.querySelectorAll('[role="tab"]'));
    const index = onglets.indexOf(document.activeElement);
    if (index < 0) return;
    let cible = null;
    if (evenement.key === "ArrowRight") cible = onglets[(index + 1) % onglets.length];
    if (evenement.key === "ArrowLeft") cible = onglets[(index - 1 + onglets.length) % onglets.length];
    if (evenement.key === "Home") cible = onglets[0];
    if (evenement.key === "End") cible = onglets[onglets.length - 1];
    if (!cible) return;
    evenement.preventDefault();
    cible.focus();
    activerOnglet(cible.id);
  }

  // -------------------------------------------------------------- catalogue #

  function categorieDe(id) {
    if (etat.categories.has(id)) return etat.categories.get(id);
    const modele = etat.modeles.find((item) => item.id === id);
    return modele ? modele.category : "chat";
  }

  async function chargerCatalogue() {
    const bouton = $("bouton-catalogue");
    bouton.disabled = true;
    afficherMessage($("message-run"), "");
    poser("resume-catalogue", () => t("cat.chargement"));
    try {
      const donnees = await api("/api/models");
      etat.modeles = donnees.models || [];
      etat.derniersOk = donnees.last_ok || [];
      etat.selection = new Set(
        etat.modeles.filter((m) => categorieDe(m.id) === "chat").map((m) => m.id)
      );
      poser("resume-catalogue", () =>
        t("cat.resume", { total: donnees.total, chat: donnees.chat })
      );
      dessinerTableau();
      majSelecteurChat();
      await rafraichirEtat();
    } catch (err) {
      poser("resume-catalogue", () => t("cat.indisponible"));
      afficherMessage($("message-run"), t("cat.erreur", { erreur: messageApi(err) }));
    } finally {
      bouton.disabled = !etat.cle.key_set;
    }
  }

  // ---------------------------------------------------------------- tableau #

  function lignes() {
    const vues = new Map();
    etat.modeles.forEach(function (modele) {
      vues.set(modele.id, {
        id: modele.id,
        category: categorieDe(modele.id),
        family: modele.family,
        reason: modele.reason,
        reason_code: modele.reason_code,
        resultat: etat.resultats.get(modele.id) || null,
      });
    });
    etat.resultats.forEach(function (resultat, id) {
      if (!vues.has(id)) {
        vues.set(id, {
          id: id,
          category: categorieDe(id),
          family: "",
          reason: "",
          reason_code: "",
          resultat: resultat,
        });
      }
    });
    return Array.from(vues.values());
  }

  function valeurTri(ligne, colonne) {
    const resultat = ligne.resultat;
    switch (colonne) {
      case "id":
        return ligne.id;
      case "category":
        return ligne.category;
      case "verdict":
        return resultat ? libelleVerdict(resultat) : "￿";
      case "ttft_ms":
      case "total_ms":
      case "approx_tps":
        return resultat && resultat[colonne] != null ? resultat[colonne] : null;
      case "tool":
        return resultat && resultat.tool ? libelleOutil(resultat.tool) : "￿";
      default:
        return ligne.id;
    }
  }

  function trier(liste) {
    const { colonne, croissant } = etat.tri;
    const signe = croissant ? 1 : -1;
    return liste.slice().sort(function (a, b) {
      const va = valeurTri(a, colonne);
      const vb = valeurTri(b, colonne);
      if (va == null && vb == null) return a.id.localeCompare(b.id);
      if (va == null) return 1; // valeurs manquantes toujours en bas
      if (vb == null) return -1;
      if (typeof va === "number" && typeof vb === "number") return (va - vb) * signe;
      return String(va).localeCompare(String(vb), window.I18N.langue()) * signe;
    });
  }

  function classeEtiquette(verdict) {
    if (verdict === "ok") return "etiquette etiquette--ok";
    if (verdict === "rate_limited" || verdict === "silent" || verdict === "stopped") {
      return "etiquette etiquette--alerte";
    }
    return "etiquette etiquette--erreur";
  }

  function detailResultat(resultat) {
    if (!resultat) return "";
    const morceaux = [];
    if (resultat.excerpt) morceaux.push(t("detail.extrait", { extrait: resultat.excerpt }));
    const message = messageServeur(resultat);
    if (message) morceaux.push(message);
    if (resultat.used_reasoning) morceaux.push(t("detail.raisonnement"));
    if (resultat.content_empty) morceaux.push(t("detail.sans.contenu"));
    if (resultat.truncated) morceaux.push(t("detail.tronquee"));
    if (resultat.eol_date) morceaux.push(t("detail.eol", { date: resultat.eol_date }));
    if (resultat.retry_after != null) {
      morceaux.push(t("detail.retry", { secondes: resultat.retry_after }));
    }
    if (resultat.status) morceaux.push("HTTP " + resultat.status);
    return morceaux.join(" · ");
  }

  function dessinerTableau() {
    const corps = $("corps-tableau");
    const filtre = $("filtre").value.trim().toLowerCase();
    const masquer = $("masquer-non-chat").checked;
    corps.textContent = "";

    const visibles = trier(lignes()).filter(function (ligne) {
      if (masquer && ligne.category !== "chat" && !ligne.resultat) return false;
      if (!filtre) return true;
      const sac = [
        ligne.id,
        ligne.family,
        libelleVerdict(ligne.resultat),
        messageServeur(ligne.resultat),
      ]
        .join(" ")
        .toLowerCase();
      return sac.includes(filtre);
    });

    visibles.forEach(function (ligne) {
      const tr = document.createElement("tr");

      const tdCase = document.createElement("td");
      const cocher = document.createElement("input");
      cocher.type = "checkbox";
      cocher.checked = etat.selection.has(ligne.id);
      cocher.setAttribute("aria-label", t("tableau.selectionner", { modele: ligne.id }));
      cocher.addEventListener("change", function () {
        if (cocher.checked) etat.selection.add(ligne.id);
        else etat.selection.delete(ligne.id);
        majEstimation();
      });
      tdCase.appendChild(cocher);
      tr.appendChild(tdCase);

      const tdId = document.createElement("td");
      tdId.className = "modele";
      tdId.textContent = ligne.id;
      tr.appendChild(tdId);

      const tdCat = document.createElement("td");
      const bouton = document.createElement("button");
      bouton.type = "button";
      bouton.className = "categorie";
      bouton.textContent =
        ligne.category === "chat" ? t("famille.chat") : libelleFamille(ligne.family);
      bouton.title = t("categorie.reclasser", { raison: raisonModele(ligne) });
      bouton.addEventListener("click", function () {
        etat.categories.set(ligne.id, ligne.category === "chat" ? "other" : "chat");
        sauverPrefs({ categories: Array.from(etat.categories.entries()) });
        dessinerTableau();
        majEstimation();
      });
      tdCat.appendChild(bouton);
      tr.appendChild(tdCat);

      const tdStatut = document.createElement("td");
      if (ligne.resultat) {
        const etiquette = document.createElement("span");
        etiquette.className = classeEtiquette(ligne.resultat.verdict);
        etiquette.textContent = libelleVerdict(ligne.resultat);
        tdStatut.appendChild(etiquette);
      } else {
        tdStatut.textContent = "—";
      }
      tr.appendChild(tdStatut);

      ["ttft_ms", "total_ms", "approx_tps"].forEach(function (colonne) {
        const td = document.createElement("td");
        td.className = "num";
        const valeur = ligne.resultat ? ligne.resultat[colonne] : null;
        td.textContent = valeur == null ? "—" : Math.round(valeur * 10) / 10;
        tr.appendChild(td);
      });

      const tdOutil = document.createElement("td");
      if (ligne.resultat && ligne.resultat.tool) {
        const outil = ligne.resultat.tool;
        const etiquette = document.createElement("span");
        etiquette.className = "etiquette" + (outil.ok ? " etiquette--ok" : " etiquette--alerte");
        etiquette.textContent = libelleOutil(outil);
        etiquette.title = messageServeur(outil);
        tdOutil.appendChild(etiquette);
      } else {
        tdOutil.textContent = "—";
      }
      tr.appendChild(tdOutil);

      const tdDetail = document.createElement("td");
      tdDetail.className = "extrait";
      tdDetail.textContent = detailResultat(ligne.resultat);
      tr.appendChild(tdDetail);

      corps.appendChild(tr);
    });

    if (!visibles.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 9;
      td.textContent = etat.modeles.length
        ? t("tableau.aucun.filtre")
        : t("tableau.chargez");
      td.className = "extrait";
      tr.appendChild(td);
      corps.appendChild(tr);
    }

    majEstimation();
  }

  function majTriEntetes() {
    document.querySelectorAll("thead th").forEach(function (th) {
      const bouton = th.querySelector("button[data-tri]");
      if (!bouton) return;
      if (bouton.dataset.tri === etat.tri.colonne) {
        th.setAttribute("aria-sort", etat.tri.croissant ? "ascending" : "descending");
      } else {
        th.removeAttribute("aria-sort");
      }
    });
  }

  // ----------------------------------------------------------------- lancement #

  function selectionVisible() {
    return Array.from(etat.selection);
  }

  function majEstimation() {
    const nombre = etat.selection.size;
    const outils = $("reglage-outils").checked;
    const requetes = nombre * (outils ? 2 : 1);
    const rpm = Number($("reglage-rpm").value) || 1;
    const minutes = requetes / rpm;
    let message = nombre
      ? t("estimation.format", { modeles: nombre, requetes: requetes }) +
        (outils ? t("estimation.outils") : "")
      : t("estimation.aucun");
    if (nombre && requetes > rpm) {
      message += t("estimation.minutes", {
        minutes: Math.round(minutes * 10) / 10,
        rpm: rpm,
      });
    }
    $("estimation").textContent = message;
    const enCours = Boolean(etat.fluxRun);
    $("bouton-lancer").disabled = !nombre || enCours || !etat.cle.key_set;
    $("bouton-tout-tester").disabled = !etat.modeles.length || enCours || !etat.cle.key_set;
    $("bouton-rapide").disabled = enCours || !etat.cle.key_set;
    $("bouton-arreter").disabled = !enCours;
    const ok = modelesOk();
    $("bouton-copier-ok").disabled = !ok.length;
    $("bouton-exporter-json").disabled = !etat.runCourant;
  }

  function modelesOk() {
    const liste = [];
    etat.resultats.forEach(function (resultat, id) {
      if (resultat.ok) liste.push(id);
    });
    return liste.sort();
  }

  async function appliquerReglages() {
    try {
      await api("/api/settings", {
        method: "POST",
        body: {
          concurrency: Number($("reglage-concurrence").value),
          rpm: Number($("reglage-rpm").value),
          probe_timeout: Number($("reglage-delai").value),
          probe_max_tokens: Number($("reglage-max-tokens").value),
        },
      });
    } catch (err) {
      afficherMessage($("message-run"), t("reglages.erreur", { erreur: messageApi(err) }));
    }
  }

  async function lancerRun(modeles) {
    if (!modeles.length) return;
    afficherMessage($("message-run"), "");
    etat.resultats = new Map();
    dessinerTableau();
    try {
      const reponse = await api("/api/runs", {
        method: "POST",
        body: {
          models: modeles,
          tool_test: $("reglage-outils").checked,
          timeout: Number($("reglage-delai").value),
          max_tokens: Number($("reglage-max-tokens").value),
          concurrency: Number($("reglage-concurrence").value),
          rpm: Number($("reglage-rpm").value),
        },
      });
      etat.runCourant = reponse.run;
      $("progression").max = reponse.run.total;
      $("progression").value = 0;
      suivreRun(reponse.run.id);
    } catch (err) {
      afficherMessage($("message-run"), t("run.lancement.refuse", { erreur: messageApi(err) }));
    }
  }

  async function suivreRun(runId) {
    if (etat.fluxRun) return;
    const controleur = new AbortController();
    etat.fluxRun = controleur;
    majEstimation();
    poser("etat-run", () => t("run.encours"));
    try {
      const reponse = await fetch("/api/runs/" + encodeURIComponent(runId) + "/events", {
        headers: EN_TETE,
        signal: controleur.signal,
      });
      if (!reponse.ok) {
        throw new Error(t("run.suivi.indisponible", { statut: reponse.status }));
      }
      await lireFlux(reponse, traiterEvenementRun);
    } catch (err) {
      if (err.name !== "AbortError") {
        afficherMessage($("message-run"), t("run.suivi.interrompu", { erreur: messageApi(err) }));
      }
    } finally {
      etat.fluxRun = null;
      majEstimation();
      rafraichirEtat().catch(function () {});
    }
  }

  function traiterEvenementRun(evenement) {
    majLimiteur(evenement.limiter);
    if (evenement.type === "run_started") {
      etat.runCourant = evenement.run;
      $("progression").max = evenement.run.total || 1;
      $("progression").value = 0;
      poser("etat-run", () =>
        t("run.debut", {
          total: evenement.run.total,
          requetes: evenement.estimated_requests,
        })
      );
    } else if (evenement.type === "result") {
      etat.resultats.set(evenement.result.model, evenement.result);
      $("progression").max = evenement.total;
      $("progression").value = evenement.done;
      poser("etat-run", () =>
        t("run.progression", {
          faits: evenement.done,
          total: evenement.total,
          requetes: evenement.requests_used,
        })
      );
      dessinerTableau();
    } else if (evenement.type === "stopping") {
      poser("etat-run", () => t("run.arret.demande"));
    } else if (evenement.type === "run_finished") {
      etat.runCourant = evenement.run;
      const resume = evenement.run;
      poser("etat-run", () =>
        t("run.resume", {
          etat: resume.state === "stopped" ? t("run.arrete") : t("run.termine"),
          ok: resume.ok,
          total: resume.done,
          requetes: resume.requests_used,
        })
      );
      majSelecteurChat();
    } else if (evenement.type === "error") {
      afficherMessage($("message-run"), messageServeur(evenement));
    }
  }

  async function arreterRun() {
    if (!etat.runCourant) return;
    try {
      await api("/api/runs/" + encodeURIComponent(etat.runCourant.id) + "/stop", { method: "POST" });
      poser("etat-run", () => t("run.arret.demande"));
    } catch (err) {
      afficherMessage($("message-run"), t("run.arret.erreur", { erreur: messageApi(err) }));
    }
  }

  /**
   * Le parcours principal en un geste : charger le catalogue s'il le faut, cocher
   * les modèles conversationnels, annoncer le coût, lancer. Les deux boutons
   * séparés restent là pour un choix à la main.
   */
  async function quelsModelesRepondent() {
    if (!etat.cle.key_set) {
      afficherMessage($("message-run"), t("cle.dabord"), "alerte");
      return;
    }
    if (etat.fluxRun) return;
    afficherMessage($("message-run"), "");
    if (!etat.modeles.length) await chargerCatalogue();
    const chat = etat.modeles.filter((m) => categorieDe(m.id) === "chat").map((m) => m.id);
    if (!chat.length) {
      afficherMessage($("message-run"), t("cat.aucun.chat"), "alerte");
      return;
    }
    const requetes = chat.length * ($("reglage-outils").checked ? 2 : 1);
    const rpm = Number($("reglage-rpm").value) || 1;
    const minutes = Math.round((requetes / rpm) * 10) / 10;
    const question =
      t("confirm.chat", { nombre: chat.length }) +
      "\n\n" +
      t("confirm.detail", { requetes: requetes, minutes: minutes, rpm: rpm });
    if (!window.confirm(question)) return;
    etat.selection = new Set(chat);
    dessinerTableau();
    await lancerRun(chat);
  }

  function toutTester() {
    const tous = etat.modeles.map((m) => m.id);
    const requetes = tous.length * ($("reglage-outils").checked ? 2 : 1);
    const rpm = Number($("reglage-rpm").value) || 1;
    const minutes = Math.round((requetes / rpm) * 10) / 10;
    const question =
      t("confirm.tous", { nombre: tous.length }) +
      "\n\n" +
      t("confirm.detail", { requetes: requetes, minutes: minutes, rpm: rpm });
    if (!window.confirm(question)) return;
    etat.selection = new Set(tous);
    dessinerTableau();
    lancerRun(tous);
  }

  // ----------------------------------------------------------------- export #

  function telecharger(nom, contenu, type) {
    const lien = document.createElement("a");
    const blob = new Blob([contenu], { type: type });
    lien.href = URL.createObjectURL(blob);
    lien.download = nom;
    document.body.appendChild(lien);
    lien.click();
    document.body.removeChild(lien);
    setTimeout(() => URL.revokeObjectURL(lien.href), 1000);
  }

  async function copierOk() {
    const liste = modelesOk();
    const contenu = liste.join("\n");
    try {
      await navigator.clipboard.writeText(contenu);
      afficherMessage($("message-run"), t("copie.faite", { nombre: liste.length }), "ok");
    } catch (err) {
      telecharger("modeles-ok.txt", contenu, "text/plain;charset=utf-8");
      afficherMessage($("message-run"), t("copie.refusee"), "alerte");
    }
  }

  async function exporterRun() {
    if (!etat.runCourant) return;
    try {
      const donnees = await api("/api/runs/" + encodeURIComponent(etat.runCourant.id));
      telecharger(etat.runCourant.id + ".json", JSON.stringify(donnees.run, null, 2), "application/json");
    } catch (err) {
      afficherMessage($("message-run"), t("export.erreur", { erreur: messageApi(err) }));
    }
  }

  // ------------------------------------------------------------- historique #

  function afficherRuns(runs) {
    const liste = $("liste-runs");
    liste.textContent = "";
    if (!runs.length) {
      const li = document.createElement("li");
      li.textContent = t("hist.vide");
      liste.appendChild(li);
      return;
    }
    runs.forEach(function (run) {
      const li = document.createElement("li");
      const quand = document.createElement("time");
      quand.dateTime = texte(run.started_at);
      quand.textContent = texte(run.started_at).replace("T", " ").replace("+00:00", " UTC");
      li.appendChild(quand);

      const resume = document.createElement("span");
      resume.className = "puce";
      resume.textContent = t("hist.resume", { ok: run.ok, total: run.total });
      li.appendChild(resume);

      if (run.options && run.options.tool_test) {
        const outils = document.createElement("span");
        outils.className = "puce";
        outils.textContent = t("hist.outils");
        li.appendChild(outils);
      }

      const requetes = document.createElement("span");
      requetes.className = "puce";
      requetes.textContent = t("hist.requetes", { nombre: run.requests_used });
      li.appendChild(requetes);

      const charger = document.createElement("button");
      charger.type = "button";
      charger.textContent = t("hist.afficher");
      charger.addEventListener("click", () => chargerRun(run.id));
      li.appendChild(charger);

      liste.appendChild(li);
    });
  }

  async function chargerRun(runId) {
    try {
      const donnees = await api("/api/runs/" + encodeURIComponent(runId));
      etat.runCourant = donnees.run;
      etat.resultats = new Map();
      (donnees.run.results || []).forEach(function (resultat) {
        etat.resultats.set(resultat.model, resultat);
      });
      dessinerTableau();
      majSelecteurChat();
      activerOnglet("onglet-modeles");
      poser("etat-run", () =>
        t("run.charge", { id: runId, ok: donnees.run.ok, total: donnees.run.total })
      );
    } catch (err) {
      afficherMessage($("message-run"), t("hist.erreur", { erreur: messageApi(err) }));
    }
  }

  // ------------------------------------------------------------------- chat #

  function majSelecteurChat() {
    const select = $("chat-modele");
    const choisi = etat.modeleChoisi;
    select.textContent = "";

    const ok = modelesOk();
    const connus = ok.length ? ok : etat.derniersOk;
    const groupes = [];
    if (etat.modelesManuels.length) groupes.push([t("groupe.manuels"), etat.modelesManuels]);
    if (connus.length) groupes.push([t("groupe.ok"), connus]);
    const chat = etat.modeles.filter((m) => categorieDe(m.id) === "chat").map((m) => m.id);
    const restants = chat.filter((id) => !connus.includes(id));
    if (restants.length) groupes.push([t("groupe.catalogue"), restants]);
    const autres = etat.modeles.filter((m) => categorieDe(m.id) !== "chat").map((m) => m.id);
    if (autres.length) groupes.push([t("groupe.autres"), autres]);

    if (!groupes.length) {
      const vide = document.createElement("option");
      vide.value = "";
      vide.textContent = t("select.vide");
      select.appendChild(vide);
    }

    groupes.forEach(function ([titre, identifiants]) {
      const groupe = document.createElement("optgroup");
      groupe.label = titre;
      identifiants.forEach(function (id) {
        const option = document.createElement("option");
        option.value = id;
        option.textContent = id;
        groupe.appendChild(option);
      });
      select.appendChild(groupe);
    });
    const saisie = document.createElement("option");
    saisie.value = SAISIE_MANUELLE;
    saisie.textContent = t("select.saisir");
    select.appendChild(saisie);

    if (choisi) select.value = choisi;
    if ((!select.value || select.value === SAISIE_MANUELLE) && select.options.length) {
      select.selectedIndex = 0;
    }
    dessinerChoixComparaison();
  }

  /** Demande un identifiant de modèle quand le catalogue n'est pas chargé. */
  function saisirModele() {
    const identifiant = (window.prompt(t("prompt.identifiant")) || "").trim();
    if (!identifiant) {
      majSelecteurChat();
      return;
    }
    if (!etat.modelesManuels.includes(identifiant)) etat.modelesManuels.push(identifiant);
    etat.modeleChoisi = identifiant;
    majSelecteurChat();
    $("chat-modele").value = identifiant;
  }

  const CLASSES_ROLE = { user: "utilisateur", assistant: "assistant", system: "systeme" };

  function creerBulle(role, classe) {
    const bulle = document.createElement("article");
    bulle.className = "bulle bulle--" + (classe || CLASSES_ROLE[role] || "assistant");
    const etiquette = document.createElement("div");
    etiquette.className = "bulle__role";
    etiquette.textContent =
      role === "user" ? t("role.vous") : role === "assistant" ? t("role.modele") : role;
    bulle.appendChild(etiquette);
    const corps = document.createElement("div");
    corps.className = "bulle__corps";
    bulle.appendChild(corps);
    $("fil").appendChild(bulle);
    $("fil").scrollTop = $("fil").scrollHeight;
    return { bulle: bulle, corps: corps };
  }

  function dessinerChat() {
    const fil = $("fil");
    fil.textContent = "";
    etat.chat.messages.forEach(function (message) {
      const { corps, bulle } = creerBulle(message.role);
      if (message.reasoning) {
        corps.appendChild(bulleRaisonnement(message.reasoning));
      }
      const contenu = document.createElement("div");
      contenu.innerHTML = window.NimMarkdown.render(message.content);
      corps.appendChild(contenu);
      if (message.stats) {
        const stats = document.createElement("div");
        stats.className = "bulle__stats";
        stats.textContent = message.stats;
        bulle.appendChild(stats);
      }
    });
    fil.scrollTop = fil.scrollHeight;
  }

  function bulleRaisonnement(texteRaisonnement) {
    const details = document.createElement("details");
    details.className = "raisonnement";
    const resume = document.createElement("summary");
    resume.textContent = t("raisonnement.resume");
    details.appendChild(resume);
    const pre = document.createElement("pre");
    pre.textContent = texteRaisonnement;
    details.appendChild(pre);
    return details;
  }

  function formaterStats(evenement) {
    const morceaux = [];
    if (evenement.ttft_ms != null) {
      morceaux.push(t("stats.ttft", { ms: Math.round(evenement.ttft_ms) }));
    }
    if (evenement.total_ms != null) {
      morceaux.push(t("stats.duree", { ms: Math.round(evenement.total_ms) }));
    }
    if (evenement.tokens_per_s != null) {
      morceaux.push(
        t("stats.tps", { tps: evenement.tokens_per_s }) +
          (evenement.tokens_estimated ? t("stats.estime") : "")
      );
    }
    if (evenement.tokens != null) morceaux.push(t("stats.tokens", { nombre: evenement.tokens }));
    else if (evenement.chars) morceaux.push(t("stats.caracteres", { nombre: evenement.chars }));
    if (evenement.finish_reason) {
      morceaux.push(t("stats.fin", { raison: libelleFin(evenement.finish_reason) }));
    }
    return morceaux.join(" · ");
  }

  async function envoyerChat(contenu) {
    const modele = $("chat-modele").value;
    if (!modele) {
      afficherMessage($("message-chat"), t("chat.choisir"), "alerte");
      return;
    }
    if (etat.chat.enCours) return;

    afficherMessage($("message-chat"), "");
    if (contenu) {
      etat.chat.messages.push({ role: "user", content: contenu });
      etat.chat.dernierePrompt = contenu;
      dessinerChat();
    }

    const controleur = new AbortController();
    etat.chat.controleur = controleur;
    etat.chat.enCours = true;
    majBoutonsChat();

    const { corps, bulle } = creerBulle("assistant");
    const zoneRaisonnement = { noeud: null, texte: "" };
    const contenuNoeud = document.createElement("div");
    contenuNoeud.className = "curseur";
    corps.appendChild(contenuNoeud);
    let reponse = "";
    let erreur = null;
    let stats = "";

    try {
      const requete = await fetch("/api/chat", {
        method: "POST",
        headers: Object.assign({ "Content-Type": "application/json" }, EN_TETE),
        signal: controleur.signal,
        body: JSON.stringify({
          model: modele,
          messages: etat.chat.messages.map((m) => ({ role: m.role, content: m.content })),
          system: $("chat-systeme").value,
          temperature: Number($("chat-temperature").value),
          max_tokens: Number($("chat-max-tokens").value),
          show_reasoning: $("chat-raisonnement").checked,
          avec_date: $("chat-date").checked,
          langue: window.I18N.langue(),
          contexte: contextePour("chat"),
        }),
      });
      if (!requete.ok) {
        let message = t("erreur.http", { statut: requete.status });
        try {
          const donnees = await requete.json();
          if (donnees && donnees.error) message = messageApi(donnees.error);
        } catch (err) {
          /* corps non JSON */
        }
        throw new Error(message);
      }

      await lireFlux(requete, function (evenement) {
        if (evenement.type === "delta") {
          reponse += evenement.text;
          contenuNoeud.innerHTML = window.NimMarkdown.render(reponse);
          $("fil").scrollTop = $("fil").scrollHeight;
        } else if (evenement.type === "reasoning") {
          zoneRaisonnement.texte += evenement.text;
          if (!zoneRaisonnement.noeud) {
            zoneRaisonnement.noeud = bulleRaisonnement("");
            zoneRaisonnement.noeud.open = true;
            corps.insertBefore(zoneRaisonnement.noeud, contenuNoeud);
          }
          zoneRaisonnement.noeud.querySelector("pre").textContent = zoneRaisonnement.texte;
        } else if (evenement.type === "done") {
          stats = formaterStats(evenement);
        } else if (evenement.type === "error") {
          erreur = evenement;
        }
      });
    } catch (err) {
      if (err.name === "AbortError") {
        stats = t("stats.interrompu");
      } else {
        erreur = { label: t("erreur.generique"), message: err.message };
      }
    } finally {
      etat.chat.enCours = false;
      etat.chat.controleur = null;
      majBoutonsChat();
      contenuNoeud.className = "";
      rafraichirEtat().catch(function () {});
    }

    if (erreur) {
      bulle.remove();
      afficherErreurChat(erreur);
      return;
    }

    etat.chat.messages.push({
      role: "assistant",
      content: reponse,
      reasoning: zoneRaisonnement.texte,
      stats: stats,
    });
    dessinerChat();
  }

  function afficherErreurChat(erreur) {
    const { corps } = creerBulle("assistant", "erreur");
    const titre = document.createElement("strong");
    titre.textContent = (libelleVerdict(erreur) || t("erreur.generique")) + " ";
    corps.appendChild(titre);
    const message = document.createElement("span");
    message.textContent = messageServeur(erreur);
    corps.appendChild(message);

    const details = [];
    if (erreur.eol_date) details.push(t("erreur.eol.annoncee", { date: erreur.eol_date }));
    if (erreur.retry_after != null) {
      details.push(t("erreur.reessayer", { secondes: erreur.retry_after }));
    }
    if (erreur.status) details.push("HTTP " + erreur.status);
    if (details.length) {
      const sous = document.createElement("div");
      sous.className = "bulle__stats";
      sous.textContent = details.join(" · ");
      corps.appendChild(sous);
    }

    const action = document.createElement("div");
    action.className = "barre-actions espace-haut";
    const changer = document.createElement("button");
    changer.type = "button";
    changer.textContent = t("bouton.changer.modele");
    changer.addEventListener("click", function () {
      $("chat-modele").focus();
    });
    action.appendChild(changer);
    const reessayer = document.createElement("button");
    reessayer.type = "button";
    reessayer.textContent = t("bouton.reessayer");
    reessayer.addEventListener("click", regenerer);
    action.appendChild(reessayer);
    corps.appendChild(action);
    $("fil").scrollTop = $("fil").scrollHeight;
  }

  function majBoutonsChat() {
    const enCours = etat.chat.enCours;
    $("chat-envoyer").disabled = enCours;
    $("chat-arreter").disabled = !enCours;
    $("chat-regenerer").disabled = enCours || !etat.chat.messages.some((m) => m.role === "user");
  }

  function regenerer() {
    if (etat.chat.enCours) return;
    while (etat.chat.messages.length && etat.chat.messages[etat.chat.messages.length - 1].role !== "user") {
      etat.chat.messages.pop();
    }
    dessinerChat();
    if (!etat.chat.messages.length) return;
    envoyerChat(null);
  }

  function exporterConversation() {
    const lignes = [t("md.conversation"), ""];
    lignes.push(t("md.modele") + "`" + $("chat-modele").value + "`");
    lignes.push(t("md.date") + new Date().toISOString());
    const systeme = $("chat-systeme").value.trim();
    if (systeme) lignes.push(t("md.systeme") + JSON.stringify(systeme));
    lignes.push("");
    etat.chat.messages.forEach(function (message) {
      lignes.push(message.role === "user" ? t("md.titre.vous") : t("md.titre.modele"));
      lignes.push("");
      if (message.reasoning) {
        lignes.push(
          "<details><summary>" + t("md.raisonnement") + "</summary>",
          "",
          "```",
          message.reasoning,
          "```",
          "",
          "</details>",
          ""
        );
      }
      lignes.push(message.content || t("md.vide"));
      if (message.stats) lignes.push("", "_" + message.stats + "_");
      lignes.push("");
    });
    telecharger("conversation-nimlab.md", lignes.join("\n"), "text/markdown;charset=utf-8");
  }

  // ------------------------------------------------------------ comparaison #

  /** Groupes proposés à la comparaison : les modèles OK du dernier test d'abord. */
  function groupesComparaison() {
    const ok = modelesOk();
    const connus = ok.length ? ok : etat.derniersOk;
    const groupes = [];
    if (connus.length) groupes.push([t("groupe.ok"), connus]);
    const manuels = etat.modelesManuels.filter((id) => !connus.includes(id));
    if (manuels.length) groupes.push([t("groupe.manuels"), manuels]);
    const chat = etat.modeles
      .filter((m) => categorieDe(m.id) === "chat")
      .map((m) => m.id)
      .filter((id) => !connus.includes(id) && !manuels.includes(id));
    if (chat.length) groupes.push([t("groupe.catalogue"), chat]);
    return groupes;
  }

  function dessinerChoixComparaison() {
    const zone = $("comp-modeles");
    if (!zone) return;
    zone.textContent = "";
    const groupes = groupesComparaison();
    if (!groupes.length) {
      const vide = document.createElement("p");
      vide.className = "aide";
      vide.textContent = t("comp.liste.vide");
      zone.appendChild(vide);
      majEstimationComparaison();
      return;
    }
    groupes.forEach(function ([titre, identifiants]) {
      const bloc = document.createElement("fieldset");
      bloc.className = "groupe-choix";
      const legende = document.createElement("legend");
      legende.textContent = titre;
      bloc.appendChild(legende);
      identifiants.forEach(function (id) {
        const ligne = document.createElement("label");
        ligne.className = "champ champ--ligne";
        const coche = document.createElement("input");
        coche.type = "checkbox";
        coche.setAttribute("aria-label", t("comp.aria.comparer", { modele: id }));
        coche.checked = etat.comparaison.selection.has(id);
        coche.addEventListener("change", function () {
          if (coche.checked) etat.comparaison.selection.add(id);
          else etat.comparaison.selection.delete(id);
          majEstimationComparaison();
        });
        const texte = document.createElement("span");
        texte.textContent = id;
        ligne.appendChild(coche);
        ligne.appendChild(texte);
        bloc.appendChild(ligne);
      });
      zone.appendChild(bloc);
    });
    majEstimationComparaison();
  }

  /** Annonce le coût de la comparaison avant de la lancer. */
  function majEstimationComparaison() {
    const nombre = etat.comparaison.selection.size;
    const simultanes =
      Number($("reglage-concurrence").value) || Number(etat.reglages.concurrency) || 1;
    if (!nombre) {
      $("comp-estimation").textContent = t("comp.vide");
    } else {
      $("comp-estimation").textContent = t("comp.estimation", {
        modeles: nombre,
        requetes: nombre,
        concurrence: simultanes,
      });
    }
    majBoutonsComparaison();
  }

  function majBoutonsComparaison() {
    const enCours = etat.comparaison.enCours;
    $("comp-lancer").disabled = enCours || etat.comparaison.selection.size === 0;
    $("comp-arreter").disabled = !enCours;
    $("comp-saisie").disabled = enCours;
  }

  function creerColonne(id) {
    const colonne = document.createElement("article");
    colonne.className = "colonne";
    colonne.dataset.modele = id;

    const entete = document.createElement("div");
    entete.className = "colonne__entete";
    const titre = document.createElement("h3");
    titre.className = "colonne__titre";
    titre.textContent = id;
    entete.appendChild(titre);

    const outils = document.createElement("div");
    outils.className = "colonne__outils";
    const agrandir = boutonColonne("⤢", t("comp.agrandir", { modele: id }));
    const masquer = boutonColonne("−", t("comp.masquer", { modele: id }));
    outils.appendChild(agrandir);
    outils.appendChild(masquer);
    entete.appendChild(outils);
    colonne.appendChild(entete);

    const stats = document.createElement("p");
    stats.className = "colonne__stats";
    stats.textContent = t("comp.attente") + "…";
    colonne.appendChild(stats);
    const corps = document.createElement("div");
    corps.className = "colonne__corps curseur";
    colonne.appendChild(corps);

    agrandir.addEventListener("click", function () {
      const grande = colonne.classList.toggle("colonne--agrandie");
      agrandir.setAttribute("aria-pressed", grande ? "true" : "false");
      nommerBouton(
        agrandir,
        t(grande ? "comp.reduire" : "comp.agrandir", { modele: id }),
        grande ? "⤡" : "⤢"
      );
      if (grande) {
        colonne.classList.remove("colonne--masquee");
        masquer.setAttribute("aria-expanded", "true");
        nommerBouton(masquer, t("comp.masquer", { modele: id }), "−");
      }
    });
    masquer.addEventListener("click", function () {
      const repliee = colonne.classList.toggle("colonne--masquee");
      masquer.setAttribute("aria-expanded", repliee ? "false" : "true");
      nommerBouton(
        masquer,
        t(repliee ? "comp.afficher" : "comp.masquer", { modele: id }),
        repliee ? "+" : "−"
      );
      if (repliee) {
        colonne.classList.remove("colonne--agrandie");
        agrandir.setAttribute("aria-pressed", "false");
        nommerBouton(agrandir, t("comp.agrandir", { modele: id }), "⤢");
      }
      majBoutonToutAfficher();
    });

    $("comp-colonnes").appendChild(colonne);
    return { racine: colonne, stats: stats, corps: corps };
  }

  function boutonColonne(signe, intitule) {
    const bouton = document.createElement("button");
    bouton.type = "button";
    bouton.className = "bouton-colonne";
    nommerBouton(bouton, intitule, signe);
    return bouton;
  }

  /** Garde l'infobulle et le nom accessible d'accord entre eux. */
  function nommerBouton(bouton, intitule, signe) {
    bouton.textContent = signe;
    bouton.title = intitule;
    bouton.setAttribute("aria-label", intitule);
  }

  /** Le bouton « Tout afficher » n'apparaît que s'il y a quelque chose à rétablir. */
  function majBoutonToutAfficher() {
    const masquees = $("comp-colonnes").querySelectorAll(".colonne--masquee").length;
    const bouton = $("comp-tout-afficher");
    bouton.hidden = masquees === 0;
    bouton.textContent = t("comp.tout.afficher.nombre", { nombre: masquees });
  }

  function toutAfficherColonnes() {
    $("comp-colonnes")
      .querySelectorAll(".colonne--masquee")
      .forEach(function (colonne) {
        colonne.classList.remove("colonne--masquee");
        const masquer = colonne.querySelectorAll(".bouton-colonne")[1];
        if (masquer) {
          masquer.setAttribute("aria-expanded", "true");
          nommerBouton(masquer, t("comp.masquer", { modele: colonne.dataset.modele || "" }), "−");
        }
      });
    majBoutonToutAfficher();
  }

  /** Une question à un modèle, rendue dans sa colonne. Ne lève jamais. */
  async function interrogerModele(id, prompt, colonne) {
    const controleur = new AbortController();
    etat.comparaison.controleurs.push(controleur);
    const raisonnement = { noeud: null, texte: "" };
    let reponse = "";
    let erreur = null;
    let stats = "";

    // Un modèle à raisonnement peut rester muet 20 s : on montre le temps qui passe
    // pour que la colonne ne paraisse pas figée.
    const debut = performance.now();
    let etiquette = t("comp.attente");
    const minuteur = setInterval(function () {
      colonne.stats.textContent = t("comp.attente.secondes", {
        etiquette: etiquette,
        secondes: Math.round((performance.now() - debut) / 1000),
      });
    }, 1000);

    try {
      const requete = await fetch("/api/chat", {
        method: "POST",
        headers: Object.assign({ "Content-Type": "application/json" }, EN_TETE),
        signal: controleur.signal,
        body: JSON.stringify({
          model: id,
          messages: [{ role: "user", content: prompt }],
          system: $("comp-systeme").value,
          temperature: Number($("comp-temperature").value),
          max_tokens: Number($("comp-max-tokens").value),
          show_reasoning: $("comp-raisonnement").checked,
          avec_date: $("comp-date").checked,
          langue: window.I18N.langue(),
          contexte: contextePour("comp"),
        }),
      });
      if (!requete.ok) {
        let message = t("erreur.http", { statut: requete.status });
        try {
          const donnees = await requete.json();
          if (donnees && donnees.error) message = messageApi(donnees.error);
        } catch (err) {
          /* corps non JSON */
        }
        throw new Error(message);
      }

      await lireFlux(requete, function (evenement) {
        if (evenement.type === "start") {
          etiquette = t("comp.encours");
        } else if (evenement.type === "delta") {
          reponse += evenement.text;
          colonne.corps.innerHTML = window.NimMarkdown.render(reponse);
        } else if (evenement.type === "reasoning") {
          raisonnement.texte += evenement.text;
          if (!raisonnement.noeud) {
            raisonnement.noeud = bulleRaisonnement("");
            colonne.racine.insertBefore(raisonnement.noeud, colonne.corps);
          }
          raisonnement.noeud.querySelector("pre").textContent = raisonnement.texte;
        } else if (evenement.type === "done") {
          stats = formaterStats(evenement);
        } else if (evenement.type === "error") {
          erreur = evenement;
        }
      });
    } catch (err) {
      if (err.name === "AbortError") stats = t("stats.interrompu");
      else erreur = { label: t("erreur.generique"), message: err.message };
    }

    clearInterval(minuteur);
    colonne.corps.classList.remove("curseur");
    if (erreur) {
      colonne.racine.classList.add("colonne--erreur");
      const details = [libelleVerdict(erreur) || t("erreur.generique")];
      if (erreur.status) details.push("HTTP " + erreur.status);
      if (erreur.eol_date) details.push(t("detail.eol", { date: erreur.eol_date }));
      if (erreur.retry_after) {
        details.push(t("erreur.reessayer", { secondes: erreur.retry_after }));
      }
      colonne.stats.textContent = details.join(" · ");
      colonne.corps.textContent = messageServeur(erreur);
    } else {
      colonne.stats.textContent = stats || t("comp.termine");
    }
    etat.comparaison.resultats.push({
      modele: id,
      reponse: reponse,
      raisonnement: raisonnement.texte,
      stats: stats,
      erreur: erreur,
    });
  }

  async function lancerComparaison(prompt) {
    const modeles = Array.from(etat.comparaison.selection);
    if (etat.comparaison.enCours || !modeles.length || !prompt) return;
    if (!etat.cle.key_set) {
      afficherMessage($("message-comparer"), t("cle.dabord"), "alerte");
      return;
    }
    afficherMessage($("message-comparer"), "");

    etat.comparaison.enCours = true;
    etat.comparaison.controleurs = [];
    etat.comparaison.resultats = [];
    etat.comparaison.prompt = prompt;
    majBoutonsComparaison();

    $("comp-colonnes").textContent = "";
    majBoutonToutAfficher();
    const travaux = modeles.map((id) => interrogerModele(id, prompt, creerColonne(id)));

    try {
      await Promise.all(travaux);
    } finally {
      etat.comparaison.enCours = false;
      etat.comparaison.controleurs = [];
      majBoutonsComparaison();
      rafraichirEtat().catch(function () {});
    }
  }

  function arreterComparaison() {
    etat.comparaison.controleurs.forEach(function (controleur) {
      controleur.abort();
    });
  }

  function exporterComparaison() {
    if (!etat.comparaison.resultats.length) {
      afficherMessage($("message-comparer"), t("comp.rien.exporter"), "alerte");
      return;
    }
    const lignes = [t("md.comparaison"), ""];
    lignes.push(t("md.date") + new Date().toISOString());
    const systeme = $("comp-systeme").value.trim();
    if (systeme) lignes.push(t("md.systeme") + JSON.stringify(systeme));
    lignes.push(t("md.temperature") + $("comp-temperature").value);
    lignes.push(t("md.maxtokens") + ($("comp-max-tokens").value || t("md.sanslimite")));
    lignes.push("", t("md.prompt"), "", etat.comparaison.prompt, "");
    etat.comparaison.resultats.forEach(function (resultat) {
      lignes.push("## " + resultat.modele, "");
      if (resultat.erreur) {
        lignes.push(
          "**" +
            (libelleVerdict(resultat.erreur) || t("erreur.generique")) +
            "** — " +
            messageServeur(resultat.erreur),
          ""
        );
        return;
      }
      if (resultat.stats) lignes.push("_" + resultat.stats + "_", "");
      if (resultat.raisonnement) {
        lignes.push(
          "<details><summary>" + t("md.raisonnement") + "</summary>",
          "",
          "```",
          resultat.raisonnement,
          "```",
          "",
          "</details>",
          ""
        );
      }
      lignes.push(resultat.reponse || t("md.vide"), "");
    });
    telecharger("comparaison-nimlab.md", lignes.join("\n"), "text/markdown;charset=utf-8");
  }


  // --------------------------------------------------- page de référence #

  /**
   * Charge une page publique côté serveur et la garde en mémoire du front, pour
   * que tous les modèles d'une comparaison lisent exactement le même texte.
   */
  async function chargerPage(prefixe) {
    const champ = $(prefixe + "-url");
    const adresse = champ.value.trim();
    if (!adresse) {
      poser(prefixe + "-url-etat", () => t("url.saisissez"));
      return;
    }
    poser(prefixe + "-url-etat", () => t("url.lecture"));
    $(prefixe + "-url-charger").disabled = true;
    try {
      const reponse = await api("/api/url", { method: "POST", body: { url: adresse } });
      const page = reponse.page;
      etat.contextes[prefixe] = page;
      poser(
        prefixe + "-url-etat",
        () =>
          t("url.chargee", {
            titre: page.titre || page.url,
            caracteres: page.caracteres,
          }) + (page.tronquee ? t("url.tronquee") : "")
      );
      $(prefixe + "-url-oublier").hidden = false;
    } catch (err) {
      etat.contextes[prefixe] = null;
      poser(prefixe + "-url-etat", () => t("url.refusee", { erreur: messageApi(err) }));
      $(prefixe + "-url-oublier").hidden = true;
    } finally {
      $(prefixe + "-url-charger").disabled = false;
    }
  }

  function oublierPage(prefixe) {
    etat.contextes[prefixe] = null;
    $(prefixe + "-url").value = "";
    poser(prefixe + "-url-etat", () => t("url.vide"));
    $(prefixe + "-url-oublier").hidden = true;
  }

  /** Le document lu, prêt à joindre à une requête de chat. */
  function contextePour(prefixe) {
    const page = etat.contextes[prefixe];
    if (!page) return undefined;
    return { url: page.url, titre: page.titre, texte: page.texte };
  }

  // ---------------------------------------------------------------- câblage #

  /** Rejoue tout ce qui est ecrit par le JS apres un changement de langue. */
  function retraduire() {
    window.I18N.appliquer();
    rendus.forEach(function (rendu, id) {
      const noeud = $(id);
      if (noeud) noeud.textContent = rendu();
    });
    majEntete();
    majMemorisation();
    majLimiteur(etat.limiteur);
    majTriEntetes();
    dessinerTableau();
    majSelecteurChat();
    dessinerChat();
    afficherRuns(etat.runs);
    majBoutonToutAfficher();
  }

  function brancher() {
    $("langue").value = window.I18N.langue();
    $("langue").addEventListener("change", function () {
      window.I18N.definir($("langue").value);
      retraduire();
    });
    $("form-cle").addEventListener("submit", definirCle);
    $("bouton-oublier-cle").addEventListener("click", oublierCle);

    document.querySelectorAll('[role="tab"]').forEach(function (onglet) {
      onglet.addEventListener("click", () => activerOnglet(onglet.id));
    });
    document.querySelector('[role="tablist"]').addEventListener("keydown", naviguerOnglets);
    document.querySelectorAll('[role="tabpanel"]').forEach(function (panneau) {
      panneau.addEventListener("beforematch", suivreRechercheDansLaPage);
    });

    $("comp-cocher-ok").addEventListener("click", function () {
      const ok = modelesOk();
      (ok.length ? ok : etat.derniersOk).forEach((id) => etat.comparaison.selection.add(id));
      dessinerChoixComparaison();
    });
    $("comp-rien-cocher").addEventListener("click", function () {
      etat.comparaison.selection.clear();
      dessinerChoixComparaison();
    });
    $("comp-exporter").addEventListener("click", exporterComparaison);
    ["chat", "comp"].forEach(function (prefixe) {
      $(prefixe + "-url-charger").addEventListener("click", () => chargerPage(prefixe));
      $(prefixe + "-url-oublier").addEventListener("click", () => oublierPage(prefixe));
      $(prefixe + "-url").addEventListener("keydown", function (evenement) {
        if (evenement.key === "Enter") {
          evenement.preventDefault();
          chargerPage(prefixe);
        }
      });
    });
    $("comp-tout-afficher").addEventListener("click", toutAfficherColonnes);
    $("comp-arreter").addEventListener("click", arreterComparaison);
    $("form-comparer").addEventListener("submit", function (evenement) {
      evenement.preventDefault();
      lancerComparaison($("comp-saisie").value.trim());
    });
    $("comp-saisie").addEventListener("keydown", function (evenement) {
      if (evenement.key === "Enter" && !evenement.shiftKey) {
        evenement.preventDefault();
        lancerComparaison($("comp-saisie").value.trim());
      }
    });

    $("bouton-catalogue").addEventListener("click", chargerCatalogue);
    $("masquer-non-chat").addEventListener("change", function () {
      sauverPrefs({ masquerNonChat: $("masquer-non-chat").checked });
      dessinerTableau();
    });
    $("filtre").addEventListener("input", dessinerTableau);
    $("bouton-tout-cocher").addEventListener("click", function () {
      const masquer = $("masquer-non-chat").checked;
      etat.selection = new Set(
        etat.modeles.filter((m) => !masquer || categorieDe(m.id) === "chat").map((m) => m.id)
      );
      dessinerTableau();
    });
    $("bouton-rien-cocher").addEventListener("click", function () {
      etat.selection = new Set();
      dessinerTableau();
    });
    $("cocher-entete").addEventListener("change", function () {
      if ($("cocher-entete").checked) $("bouton-tout-cocher").click();
      else $("bouton-rien-cocher").click();
    });

    document.querySelectorAll("thead button[data-tri]").forEach(function (bouton) {
      bouton.addEventListener("click", function () {
        const colonne = bouton.dataset.tri;
        if (etat.tri.colonne === colonne) etat.tri.croissant = !etat.tri.croissant;
        else etat.tri = { colonne: colonne, croissant: true };
        majTriEntetes();
        dessinerTableau();
      });
    });

    ["reglage-concurrence", "reglage-rpm", "reglage-delai", "reglage-max-tokens"].forEach(function (id) {
      $(id).addEventListener("change", function () {
        appliquerReglages();
        majEstimation();
        majEstimationComparaison();
      });
    });
    $("reglage-outils").addEventListener("change", majEstimation);

    $("bouton-rapide").addEventListener("click", quelsModelesRepondent);
    $("bouton-lancer").addEventListener("click", () => lancerRun(selectionVisible()));
    $("bouton-tout-tester").addEventListener("click", toutTester);
    $("bouton-arreter").addEventListener("click", arreterRun);
    $("bouton-copier-ok").addEventListener("click", copierOk);
    $("bouton-exporter-json").addEventListener("click", exporterRun);

    $("form-chat").addEventListener("submit", function (evenement) {
      evenement.preventDefault();
      const champ = $("chat-saisie");
      const contenu = champ.value.trim();
      if (!contenu) return;
      champ.value = "";
      envoyerChat(contenu);
    });
    $("chat-saisie").addEventListener("keydown", function (evenement) {
      if (evenement.key === "Enter" && !evenement.shiftKey) {
        evenement.preventDefault();
        $("form-chat").requestSubmit();
      }
    });
    $("chat-arreter").addEventListener("click", function () {
      if (etat.chat.controleur) etat.chat.controleur.abort();
    });
    $("chat-regenerer").addEventListener("click", regenerer);
    $("chat-effacer").addEventListener("click", function () {
      etat.chat.messages = [];
      dessinerChat();
      majBoutonsChat();
      afficherMessage($("message-chat"), "");
    });
    $("chat-exporter").addEventListener("click", exporterConversation);

    ["chat-modele", "chat-systeme", "chat-temperature", "chat-max-tokens", "chat-raisonnement"].forEach(
      function (id) {
        $(id).addEventListener("change", function () {
          if ($("chat-modele").value === SAISIE_MANUELLE) {
            saisirModele();
            return;
          }
          etat.modeleChoisi = $("chat-modele").value;
          sauverPrefs({
            modele: $("chat-modele").value,
            systeme: $("chat-systeme").value,
            temperature: $("chat-temperature").value,
            maxTokens: $("chat-max-tokens").value,
            raisonnement: $("chat-raisonnement").checked,
          });
        });
      }
    );
  }

  function appliquerPrefs() {
    const prefs = chargerPrefs();
    if (prefs.masquerNonChat != null) $("masquer-non-chat").checked = Boolean(prefs.masquerNonChat);
    if (prefs.systeme) $("chat-systeme").value = prefs.systeme;
    if (prefs.temperature) $("chat-temperature").value = prefs.temperature;
    if (prefs.maxTokens && !prefs.plafondFacultatif) {
      // Les plafonds sont devenus facultatifs : on oublie une fois le 1024 enregistré
      // avant, sans toucher au reste des préférences.
      sauverPrefs({ maxTokens: "", plafondFacultatif: true });
    } else if (prefs.maxTokens) {
      $("chat-max-tokens").value = prefs.maxTokens;
    }
    if (prefs.raisonnement != null) $("chat-raisonnement").checked = Boolean(prefs.raisonnement);
    if (Array.isArray(prefs.categories)) etat.categories = new Map(prefs.categories);
    if (prefs.modele) etat.modeleChoisi = prefs.modele;
  }

  async function demarrer() {
    window.I18N.appliquer();
    const jeton = lireJeton();
    if (jeton) EN_TETE["X-NIMLab-Token"] = jeton;
    appliquerPrefs();
    brancher();
    majTriEntetes();
    dessinerChat();
    majBoutonsChat();
    try {
      await rafraichirEtat();
    } catch (err) {
      const sansJeton = err.code === "missing_token" || err.code === "bad_token";
      afficherMessage(
        $("message-cle"),
        sansJeton
          ? t("acces.refuse")
          : t("serveur.injoignable", { erreur: messageApi(err) })
      );
    }
    dessinerTableau();
    if (!etat.cle.key_set) $("saisie-cle").focus({ preventScroll: true });
    setInterval(function () {
      if (!etat.fluxRun && !etat.chat.enCours && !etat.comparaison.enCours) {
        api("/api/state")
          .then(function (donnees) {
            etat.cle = donnees.key;
            majLimiteur(donnees.limiter);
            majEntete();
          })
          .catch(function () {});
      }
    }, 5000);
  }

  document.addEventListener("DOMContentLoaded", demarrer);
})();
