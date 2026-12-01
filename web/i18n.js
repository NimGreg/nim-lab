/* Traductions de l'interface.
 *
 * Deux dictionnaires de clés identiques (`fr` et `en`), un test Python
 * (tests/test_i18n.py) vérifie qu'ils ne divergent pas et que toute clé
 * employée dans index.html ou app.js existe bien ici.
 *
 * Les textes venus du serveur ne sont jamais traduits tels quels : le serveur
 * envoie des codes stables (`verdict`, `error.code`, `message_code`,
 * `reason_code`, `family`) et c'est ce code qui sert de clé. L'historique
 * reste donc lisible dans la langue courante, quelle que soit la langue au
 * moment du run.
 *
 * Dans une valeur, `{nom}` est remplacé par le paramètre `nom`, et un
 * fragment entre accents graves devient un élément <code>.
 */
(function () {
  "use strict";

  const CLE_STOCKAGE = "nimlab.langue.v1";
  const LANGUES = ["fr", "en"];
  const DEFAUT = "fr";

  const TEXTES = {
    fr: {
      // ------------------------------------------------------------ cadre
      "langue.label": "Langue de l'interface",
      "saut.contenu": "Aller au contenu",
      "onglets.aria": "Sections",
      "onglet.modeles": "Test des modèles",
      "onglet.chat": "Chat",
      "onglet.comparer": "Comparer",
      "onglet.historique": "Historique",

      // ------------------------------------------------------------ puces
      "puce.relais": "relais : ",
      "puce.relais.initial": "relais : …",
      "puce.relais.titre": "Toutes les requêtes passent par {base}",
      "puce.cle.initial": "clé : …",
      "puce.cle.definie": "clé définie : {indice}",
      "puce.cle.absente": "clé absente",
      "puce.cle.absente.titre": "Aucune clé en mémoire du serveur",
      "puce.cle.source": "Source : {source}",
      "source.env": "variable d'environnement",
      "source.fichier": "fichier chiffré mémorisé",
      "source.ui": "saisie dans l'interface",
      "source.inconnue": "inconnue",
      "debit.initial": "0 req / dernière minute",
      "debit.titre": "Requêtes envoyées par ce serveur sur les 60 dernières secondes",
      "debit.format": "{envoyees} / {budget} req sur la dernière minute",
      "debit.detail": "{actifs} en cours, {attente} en file",
      "debit.pause": ", pause {secondes} s (Retry-After)",

      // -------------------------------------------------------------- clé
      "cle.titre": "Clé API NVIDIA",
      "cle.aide":
        "La clé reste en mémoire du serveur local : jamais journalisée, jamais renvoyée à cette page, qui n'en affiche que les quatre derniers caractères. Par défaut elle disparaît à l'extinction ; cochez ci-dessous pour la mémoriser, chiffrée par Windows pour votre seul compte. Définissez `NVIDIA_API_KEY` avant le lancement pour éviter la saisie.",
      "cle.champ": "Clé (champ masqué)",
      "cle.definir": "Définir la clé",
      "cle.oublier": "Oublier la clé",
      "cle.memoriser": "Se souvenir de la clé sur cette machine",
      "cle.memoriser.long": "Se souvenir de la clé sur cette machine (chiffrée par Windows)",
      "cle.memorisee": "Clé mémorisée, chiffrée par Windows pour votre compte",
      "cle.fichier": "Fichier : {chemin}",
      "cle.stockage.indisponible": "mémorisation indisponible",
      "cle.saisissez": "Saisissez une clé.",
      "cle.enregistree": "Clé enregistrée : {indice}",
      "cle.enregistree.memorisee": ", mémorisée chiffrée pour les prochains lancements",
      "cle.avertissement": "Clé en mémoire, mais {avertissement}",
      "cle.refusee": "Refusée : {erreur}",
      "cle.oubliee": "Clé oubliée.",
      "cle.oubliee.fichier": "Clé oubliée, fichier mémorisé supprimé.",
      "cle.dabord": "Définissez d'abord la clé API.",

      // --------------------------------------------------- tour d'horizon
      "rapide.titre": "Quels modèles répondent aujourd'hui ?",
      "rapide.aide":
        "Le parcours habituel en un geste : le catalogue est chargé, les modèles conversationnels sont testés, le tableau dit lesquels répondent vraiment. Le nombre de requêtes est annoncé avant de partir.",
      "rapide.bouton": "Lancer le tour d'horizon",

      // -------------------------------------------------------- catalogue
      "cat.titre": "1. Catalogue",
      "cat.aide": "Pour choisir les modèles à la main.",
      "cat.charger": "Charger le catalogue",
      "cat.masquer": "Masquer les modèles non-chat",
      "cat.filtrer.sr": "Filtrer les modèles",
      "cat.filtrer.ph": "Filtrer (nom, statut…)",
      "cat.tout": "Tout cocher",
      "cat.rien": "Rien cocher",
      "cat.vide": "Aucun catalogue chargé.",
      "cat.chargement": "Chargement du catalogue…",
      "cat.resume":
        "{total} modèles listés, dont {chat} supposés conversationnels. Les non-chat ne sont pas sélectionnés par défaut.",
      "cat.indisponible": "Catalogue indisponible.",
      "cat.erreur": "Catalogue : {erreur}",
      "cat.aucun.chat": "Aucun modèle conversationnel dans le catalogue.",

      // ----------------------------------------------------- réglages run
      "reglages.titre": "2. Réglages du test",
      "reglages.concurrence": "Appels simultanés",
      "reglages.rpm": "Budget requêtes / minute",
      "reglages.delai": "Délai de silence (s)",
      "reglages.maxtokens": "max_tokens du test",
      "reglages.outils": "Tester aussi le tool calling (double le nombre de requêtes)",
      "reglages.erreur": "Réglages : {erreur}",
      "placeholder.sanslimite": "sans limite",
      "placeholder.optionnel": "Optionnel",
      "prompt.test": "Prompt de test : « {prompt} »",

      // ----------------------------------------------------- lancement run
      "lancement.titre": "3. Lancement",
      "lancement.lancer": "Lancer le test",
      "lancement.tout": "Tout tester…",
      "lancement.copier": "Copier les identifiants OK",
      "lancement.exporter": "Exporter le run (JSON)",
      "lancement.attente": "en attente",
      "arreter": "Arrêter",
      "estimation.aucun": "0 modèle sélectionné.",
      "estimation.format": "{modeles} modèle(s) sélectionné(s) → {requetes} requête(s) vers NIM",
      "estimation.outils": " (test + outils)",
      "estimation.minutes": " ; environ {minutes} min au budget de {rpm} req/min",
      "confirm.chat": "Tester les {nombre} modèles conversationnels du catalogue ?",
      "confirm.tous": "Tester les {nombre} modèles du catalogue, y compris les non-chat ?",
      "confirm.detail": "{requetes} requêtes vers NIM, soit environ {minutes} min au budget de {rpm} req/min.",
      "run.encours": "run en cours…",
      "run.lancement.refuse": "Lancement refusé : {erreur}",
      "run.suivi.indisponible": "suivi indisponible (HTTP {statut})",
      "run.suivi.interrompu": "Suivi interrompu : {erreur}",
      "run.debut": "0 / {total} — jusqu'à {requetes} requêtes",
      "run.progression": "{faits} / {total} — {requetes} requêtes envoyées",
      "run.arret.demande": "arrêt demandé…",
      "run.arret.erreur": "Arrêt : {erreur}",
      "run.arrete": "arrêté",
      "run.termine": "terminé",
      "run.resume": "{etat} — {ok} OK sur {total} testés, {requetes} requêtes",
      "run.charge": "run {id} — {ok} OK sur {total}",
      "copie.faite": "{nombre} identifiants copiés.",
      "copie.refusee": "Presse-papiers refusé : fichier téléchargé à la place.",
      "export.erreur": "Export : {erreur}",

      // ---------------------------------------------------------- tableau
      "tableau.caption": "Résultats du test des modèles, triables par colonne",
      "tableau.selection": "Sélection",
      "tableau.cocher.aria": "Tout cocher ou décocher",
      "tableau.selectionner": "Sélectionner {modele}",
      "colonne.modele": "Modèle",
      "colonne.categorie": "Catégorie",
      "colonne.statut": "Statut",
      "colonne.ttft": "TTFT (ms)",
      "colonne.duree": "Durée (ms)",
      "colonne.tps": "~tok/s",
      "colonne.outils": "Outils",
      "colonne.detail": "Détail",
      "tableau.aucun.filtre": "Aucun modèle ne correspond au filtre.",
      "tableau.chargez": "Chargez le catalogue pour commencer.",
      "categorie.reclasser": "{raison} — cliquer pour reclasser à la main",
      "detail.extrait": "« {extrait} »",
      "detail.raisonnement": "raisonnement présent",
      "detail.sans.contenu": "aucun contenu hors raisonnement",
      "detail.tronquee": "lecture tronquée",
      "detail.eol": "fin de vie : {date}",
      "detail.retry": "Retry-After : {secondes} s",

      // ------------------------------------------------------------- chat
      "chat.reglages": "Réglages",
      "chat.modele": "Modèle",
      "chat.systeme": "Prompt système",
      "chat.temperature": "Température",
      "chat.raisonnement": "Afficher le raisonnement s'il y en a",
      "chat.date": "Donner la date du jour au modèle",
      "chat.effacer": "Effacer",
      "chat.exporter": "Exporter en markdown",
      "chat.note": "Rien n'est envoyé ailleurs qu'à NIM, via le serveur local.",
      "chat.conversation": "Conversation",
      "chat.votre.message": "Votre message",
      "chat.saisie.ph": "Votre message (Entrée pour envoyer, Maj+Entrée pour une nouvelle ligne)",
      "chat.envoyer": "Envoyer",
      "chat.regenerer": "Régénérer",
      "chat.choisir": "Choisissez un modèle (chargez le catalogue si besoin).",
      "groupe.manuels": "Saisis à la main",
      "groupe.ok": "Modèles OK du dernier test",
      "groupe.catalogue": "Catalogue (supposés chat)",
      "groupe.autres": "Autres modèles",
      "select.vide": "Chargez le catalogue ou lancez un test",
      "select.saisir": "Saisir un identifiant…",
      "prompt.identifiant": "Identifiant du modèle (ex. meta/llama-3.3-70b-instruct)",
      "role.vous": "vous",
      "role.modele": "modèle",
      "raisonnement.resume": "Raisonnement du modèle",
      "stats.ttft": "TTFT {ms} ms",
      "stats.duree": "durée {ms} ms",
      "stats.tps": "{tps} tok/s",
      "stats.estime": " (estimé)",
      "stats.tokens": "{nombre} tokens de sortie",
      "stats.caracteres": "{nombre} caractères",
      "stats.fin": "fin : {raison}",
      "stats.interrompu": "interrompu par l'utilisateur",
      "erreur.generique": "ERREUR",
      "erreur.eol.annoncee": "fin de vie annoncée le {date}",
      "erreur.reessayer": "réessayer dans {secondes} s",
      "bouton.changer.modele": "Changer de modèle",
      "bouton.reessayer": "Réessayer",

      // ------------------------------------------------------- comparaison
      "comp.titre": "Modèles à comparer",
      "comp.aide":
        "Le même prompt part vers chaque modèle coché, en une seule question sans historique. Le limiteur reste en vigueur : au-delà de la concurrence réglée dans l'onglet de test, les requêtes attendent leur tour.",
      "comp.cocher.ok": "Cocher les modèles OK",
      "comp.comparaison": "Comparaison",
      "comp.prompt.label": "Prompt à comparer",
      "comp.saisie.ph": "Le prompt envoyé à tous les modèles cochés (Entrée pour lancer)",
      "comp.lancer": "Comparer",
      "comp.vide": "Aucun modèle coché.",
      "comp.liste.vide": "Lancez un test ou chargez le catalogue pour choisir des modèles.",
      "comp.aria.comparer": "Comparer {modele}",
      "comp.estimation": "{modeles} modèle(s) coché(s) → {requetes} requête(s) vers NIM, {concurrence} à la fois au plus.",
      "comp.attente": "en attente d'un créneau",
      "comp.attente.secondes": "{etiquette}… {secondes} s",
      "comp.encours": "en cours",
      "comp.termine": "terminé",
      "comp.agrandir": "Agrandir {modele}",
      "comp.reduire": "Réduire {modele}",
      "comp.masquer": "Masquer {modele}",
      "comp.afficher": "Afficher {modele}",
      "comp.tout.afficher": "Tout afficher",
      "comp.tout.afficher.nombre": "Tout afficher ({nombre} masqué(s))",
      "comp.rien.exporter": "Rien à exporter : lancez d'abord une comparaison.",

      // ---------------------------------------------------- page à lire
      "url.etiquette": "Page de référence (facultatif)",
      "url.charger": "Charger",
      "url.retirer": "Retirer",
      "url.vide": "Aucune page chargée.",
      "url.saisissez": "Saisissez une adresse.",
      "url.lecture": "Lecture en cours…",
      "url.chargee": "Page chargée : {titre} — {caracteres} caractères",
      "url.tronquee": " (tronquée)",
      "url.refusee": "Refusée : {erreur}",

      // ------------------------------------------------------- historique
      "hist.titre": "Runs enregistrés",
      "hist.aide":
        "Conservés dans `results/runs.json`, sans aucune clé. Cliquez sur un run pour afficher ses résultats dans le tableau.",
      "hist.vide": "Aucun run enregistré pour l'instant.",
      "hist.resume": "{ok} OK / {total} testés",
      "hist.outils": "outils testés",
      "hist.requetes": "{nombre} requêtes",
      "hist.afficher": "Afficher",
      "hist.erreur": "Chargement du run : {erreur}",

      // ------------------------------------------------------- markdown
      "md.conversation": "# Conversation NIM Lab",
      "md.comparaison": "# Comparaison NIM Lab",
      "md.modele": "- Modèle : ",
      "md.date": "- Date : ",
      "md.systeme": "- Prompt système : ",
      "md.temperature": "- Température : ",
      "md.maxtokens": "- max_tokens : ",
      "md.sanslimite": "sans limite",
      "md.titre.vous": "## Vous",
      "md.titre.modele": "## Modèle",
      "md.prompt": "## Prompt",
      "md.raisonnement": "Raisonnement",
      "md.vide": "_(vide)_",

      // ------------------------------------------------------ transport
      "erreur.http": "erreur HTTP {statut}",
      "erreur.inconnue": "erreur inconnue",
      "flux.indisponible": "flux non disponible dans ce navigateur",
      "acces.refuse": "Accès refusé : rouvrez cette page avec ?token=… fourni au démarrage du serveur.",
      "serveur.injoignable": "Serveur injoignable : {erreur}",

      // --------------------------------------------- verdicts du serveur
      "verdict.ok": "OK",
      "verdict.eol": "RETIRÉ",
      "verdict.not_found": "INTROUVABLE",
      "verdict.auth": "CLÉ REFUSÉE",
      "verdict.rate_limited": "LIMITÉ",
      "verdict.silent": "SILENCIEUX",
      "verdict.server_error": "ERREUR SERVEUR",
      "verdict.network": "RÉSEAU",
      "verdict.bad_request": "REQUÊTE REFUSÉE",
      "verdict.bad_stream": "FLUX INVALIDE",
      "verdict.stopped": "ARRÊTÉ",
      "verdict.no_key": "CLÉ MANQUANTE",

      // ------------------------------- messages écrits par le serveur
      "msg.accepted": "réponse acceptée",
      "msg.eol": "modèle retiré du catalogue (end of life)",
      "msg.not_found": "modèle introuvable sur ce point d'accès",
      "msg.auth": "clé API refusée ou sans accès à ce modèle",
      "msg.rate_limited": "plafond de requêtes atteint",
      "msg.rate_limited.retry": "plafond de requêtes atteint — réessayer dans {secondes} s",
      "msg.bad_request": "requête refusée ({statut})",
      "msg.server_error": "erreur serveur amont ({statut})",
      "msg.silent": "aucun jeton reçu avant la fin du délai",
      "msg.bad_stream": "le modèle a fermé le flux sans envoyer de jeton",
      "msg.limiteur.sature": "budget local de requêtes saturé ; réessayez dans un instant",
      "msg.reseau.sans.reponse": "aucune réponse HTTP (connexion ou en-têtes) avant la fin du délai",
      "msg.flux.erreur": "erreur dans le flux",
      "msg.flux.sans.contenu": "flux reçu sans aucun contenu ni raisonnement",
      "msg.hors.sse": "réponse reçue mais hors format SSE (aucun événement exploitable)",
      "msg.flux.vide": "flux vide : aucun octet avant la fermeture",
      "msg.repond": "répond",
      "msg.repond.raisonnement": "répond uniquement par du raisonnement (reasoning_content)",
      "msg.repond.interrompu": "répond (lecture interrompue avant la fin)",
      "msg.repond.coupe": "répond (flux coupé avant la fin)",
      "msg.outil.ignore": "test d'outil ignoré : le modèle ne répond pas",
      "msg.annule.avant.envoi": "test annulé avant envoi",
      "msg.outil.annule": "test d'outil annulé avant envoi",
      "msg.outil.non.json": "réponse non JSON",
      "msg.outil.sans.appel": "aucun tool_call",
      "msg.outil.sans.appel.texte": "aucun tool_call ; texte renvoyé : {extrait}",
      "msg.outil.mauvais.nom": "outil inattendu : {nom}",
      "msg.outil.args.illisibles": "arguments non décodables en JSON",
      "msg.outil.args.pas.objet": "arguments JSON qui ne sont pas un objet",
      "msg.outil.bien.forme": "tool_call bien formé",
      "msg.stockage.hors.windows":
        "mémorisation refusée hors Windows : pas de chiffrement système accessible sans dépendance, et une clé en clair sur disque n'est pas acceptable",

      // --------------------------------- erreurs de l'API locale, par code
      "erreur.busy": "Limiteur saturé, réessayez dans un instant.",
      "erreur.run_active": "Un run est déjà en cours.",
      "erreur.upstream": "Le service amont est injoignable ou illisible.",
      "erreur.not_found": "Introuvable.",
      "erreur.missing_token": "Jeton d'accès requis.",
      "erreur.bad_token": "Jeton d'accès refusé.",
      "erreur.no_key": "Aucune clé API définie.",
      "erreur.not_allowed": "Requête refusée par le serveur local.",
      "erreur.internal": "Erreur interne du serveur local.",

      // ------------------------- refus de lecture d'adresse (webfetch.py)
      "erreur.url.vide": "Adresse vide.",
      "erreur.url.schema": "Schéma refusé : {scheme} — http ou https seulement.",
      "erreur.url.sans.hote": "Adresse sans nom d'hôte.",
      "erreur.url.identifiants": "Les identifiants dans l'adresse ne sont pas acceptés.",
      "erreur.url.port": "Port invalide dans l'adresse.",
      "erreur.url.hote.introuvable": "Hôte introuvable : {host}.",
      "erreur.url.privee":
        "Adresse locale ou privée refusée ({ip}) : le lecteur ne sort que vers l'Internet public.",
      "erreur.url.type.contenu": "Type de contenu refusé : {type} — texte uniquement.",
      "erreur.url.statut": "La page a répondu {status}.",
      "erreur.url.injoignable": "Page injoignable : {reason}.",
      "erreur.url.delai": "La page n'a pas répondu à temps.",

      // ----------------------------- familles et raisons (codes serveur)
      "famille.chat": "chat",
      "famille.embeddings": "embeddings",
      "famille.rerank": "reclassement",
      "famille.garde-fou": "garde-fou",
      "famille.vision": "vision",
      "famille.document": "document",
      "famille.traduction": "traduction",
      "famille.audio": "audio",
      "famille.image": "image",
      "famille.vidéo": "vidéo",
      "famille.science": "science",
      "famille.autre": "autre",

      "raison.chat.force": "forcé comme modèle de chat",
      "raison.chat.suppose": "supposé conversationnel (aucun motif non-chat)",
      "raison.embeddings": "modèle d'embeddings",
      "raison.rerank": "modèle de reclassement",
      "raison.retriever": "modèle de recherche",
      "raison.garde-fou": "modèle de garde-fou / sécurité",
      "raison.topic": "contrôle de sujet",
      "raison.jailbreak": "détection de contournement",
      "raison.clip": "encodeur image/texte",
      "raison.encodeur-visuel": "encodeur visuel",
      "raison.ocr": "reconnaissance de texte",
      "raison.document": "analyse de document",
      "raison.tableau": "analyse de tableau",
      "raison.graphique": "analyse de graphique",
      "raison.traduction": "modèle de traduction",
      "raison.traduction-parole": "traduction parole/texte",
      "raison.audio": "modèle audio",
      "raison.transcription": "transcription audio",
      "raison.tts": "synthèse vocale",
      "raison.animation": "animation faciale",
      "raison.image": "génération d'images",
      "raison.image3d": "génération d'images/3D",
      "raison.video": "modèle vidéo/monde",
      "raison.profondeur": "estimation de profondeur",
      "raison.segmentation": "segmentation",
      "raison.detection": "détection d'objets",
      "raison.molecule": "modèle moléculaire",
      "raison.docking": "amarrage moléculaire",
      "raison.proteine.repliement": "repliement de protéines",
      "raison.proteine.conception": "conception de protéines",
      "raison.proteine": "modèle de protéines",
      "raison.genome": "modèle génomique",
      "raison.meteo": "modèle météo",

      // --------------------------------- verdicts du test d'outil
      "outil.verdict.ok": "OUTIL OK",
      "outil.verdict.invalid_args": "ARGUMENTS INVALIDES",
      "outil.verdict.wrong_name": "MAUVAIS OUTIL",
      "outil.verdict.no_call": "PAS D'APPEL D'OUTIL",
      "outil.verdict.error": "ERREUR",
      "outil.verdict.skipped": "NON TESTÉ",

      // ------------------------------- nos propres finish_reason
      "fin.timeout": "délai dépassé",
      "fin.stream_cut": "flux coupé"
    },

    en: {
      // ------------------------------------------------------------ frame
      "langue.label": "Interface language",
      "saut.contenu": "Skip to content",
      "onglets.aria": "Sections",
      "onglet.modeles": "Model check",
      "onglet.chat": "Chat",
      "onglet.comparer": "Compare",
      "onglet.historique": "History",

      // ------------------------------------------------------------ chips
      "puce.relais": "relay: ",
      "puce.relais.initial": "relay: …",
      "puce.relais.titre": "Every request goes through {base}",
      "puce.cle.initial": "key: …",
      "puce.cle.definie": "key set: {indice}",
      "puce.cle.absente": "no key",
      "puce.cle.absente.titre": "No key in the server's memory",
      "puce.cle.source": "Source: {source}",
      "source.env": "environment variable",
      "source.fichier": "remembered encrypted file",
      "source.ui": "typed in the interface",
      "source.inconnue": "unknown",
      "debit.initial": "0 req / last minute",
      "debit.titre": "Requests this server sent over the last 60 seconds",
      "debit.format": "{envoyees} / {budget} req in the last minute",
      "debit.detail": "{actifs} running, {attente} queued",
      "debit.pause": ", paused {secondes} s (Retry-After)",

      // -------------------------------------------------------------- key
      "cle.titre": "NVIDIA API key",
      "cle.aide":
        "The key stays in the local server's memory: never logged, never sent back to this page, which shows only its last four characters. By default it is gone when the server stops; tick the box below to remember it, encrypted by Windows for your account alone. Set `NVIDIA_API_KEY` before launching to skip typing it.",
      "cle.champ": "Key (masked field)",
      "cle.definir": "Set the key",
      "cle.oublier": "Forget the key",
      "cle.memoriser": "Remember the key on this machine",
      "cle.memoriser.long": "Remember the key on this machine (encrypted by Windows)",
      "cle.memorisee": "Key remembered, encrypted by Windows for your account",
      "cle.fichier": "File: {chemin}",
      "cle.stockage.indisponible": "remembering unavailable",
      "cle.saisissez": "Type a key.",
      "cle.enregistree": "Key stored: {indice}",
      "cle.enregistree.memorisee": ", remembered encrypted for future launches",
      "cle.avertissement": "Key in memory, but {avertissement}",
      "cle.refusee": "Rejected: {erreur}",
      "cle.oubliee": "Key forgotten.",
      "cle.oubliee.fichier": "Key forgotten, remembered file deleted.",
      "cle.dabord": "Set the API key first.",

      // ------------------------------------------------------- quick sweep
      "rapide.titre": "Which models answer today?",
      "rapide.aide":
        "The usual route in one move: the catalogue is loaded, the conversational models are tried, and the table says which ones actually answer. The number of requests is announced before anything starts.",
      "rapide.bouton": "Run the sweep",

      // -------------------------------------------------------- catalogue
      "cat.titre": "1. Catalogue",
      "cat.aide": "For picking models by hand.",
      "cat.charger": "Load the catalogue",
      "cat.masquer": "Hide non-chat models",
      "cat.filtrer.sr": "Filter models",
      "cat.filtrer.ph": "Filter (name, status…)",
      "cat.tout": "Select all",
      "cat.rien": "Select none",
      "cat.vide": "No catalogue loaded.",
      "cat.chargement": "Loading the catalogue…",
      "cat.resume":
        "{total} models listed, {chat} of them probably conversational. Non-chat models are not selected by default.",
      "cat.indisponible": "Catalogue unavailable.",
      "cat.erreur": "Catalogue: {erreur}",
      "cat.aucun.chat": "No conversational model in the catalogue.",

      // ------------------------------------------------------ run settings
      "reglages.titre": "2. Test settings",
      "reglages.concurrence": "Concurrent calls",
      "reglages.rpm": "Request budget / minute",
      "reglages.delai": "Silence timeout (s)",
      "reglages.maxtokens": "test max_tokens",
      "reglages.outils": "Also check tool calling (doubles the number of requests)",
      "reglages.erreur": "Settings: {erreur}",
      "placeholder.sanslimite": "no limit",
      "placeholder.optionnel": "Optional",
      "prompt.test": "Test prompt: “{prompt}”",

      // -------------------------------------------------------- run launch
      "lancement.titre": "3. Run",
      "lancement.lancer": "Run the test",
      "lancement.tout": "Test everything…",
      "lancement.copier": "Copy the OK ids",
      "lancement.exporter": "Export the run (JSON)",
      "lancement.attente": "idle",
      "arreter": "Stop",
      "estimation.aucun": "No model selected.",
      "estimation.format": "{modeles} model(s) selected → {requetes} request(s) to NIM",
      "estimation.outils": " (test + tools)",
      "estimation.minutes": "; about {minutes} min at a budget of {rpm} req/min",
      "confirm.chat": "Test the {nombre} conversational models in the catalogue?",
      "confirm.tous": "Test all {nombre} models in the catalogue, non-chat ones included?",
      "confirm.detail": "{requetes} requests to NIM, so about {minutes} min at a budget of {rpm} req/min.",
      "run.encours": "run in progress…",
      "run.lancement.refuse": "Launch refused: {erreur}",
      "run.suivi.indisponible": "tracking unavailable (HTTP {statut})",
      "run.suivi.interrompu": "Tracking interrupted: {erreur}",
      "run.debut": "0 / {total} — up to {requetes} requests",
      "run.progression": "{faits} / {total} — {requetes} requests sent",
      "run.arret.demande": "stop requested…",
      "run.arret.erreur": "Stop: {erreur}",
      "run.arrete": "stopped",
      "run.termine": "finished",
      "run.resume": "{etat} — {ok} OK out of {total} tested, {requetes} requests",
      "run.charge": "run {id} — {ok} OK out of {total}",
      "copie.faite": "{nombre} ids copied.",
      "copie.refusee": "Clipboard refused: file downloaded instead.",
      "export.erreur": "Export: {erreur}",

      // ------------------------------------------------------------- table
      "tableau.caption": "Model test results, sortable by column",
      "tableau.selection": "Selection",
      "tableau.cocher.aria": "Check or uncheck all",
      "tableau.selectionner": "Select {modele}",
      "colonne.modele": "Model",
      "colonne.categorie": "Category",
      "colonne.statut": "Status",
      "colonne.ttft": "TTFT (ms)",
      "colonne.duree": "Duration (ms)",
      "colonne.tps": "~tok/s",
      "colonne.outils": "Tools",
      "colonne.detail": "Detail",
      "tableau.aucun.filtre": "No model matches the filter.",
      "tableau.chargez": "Load the catalogue to begin.",
      "categorie.reclasser": "{raison} — click to reclassify by hand",
      "detail.extrait": "“{extrait}”",
      "detail.raisonnement": "reasoning present",
      "detail.sans.contenu": "no content besides reasoning",
      "detail.tronquee": "truncated read",
      "detail.eol": "end of life: {date}",
      "detail.retry": "Retry-After: {secondes} s",

      // ------------------------------------------------------------- chat
      "chat.reglages": "Settings",
      "chat.modele": "Model",
      "chat.systeme": "System prompt",
      "chat.temperature": "Temperature",
      "chat.raisonnement": "Show reasoning if there is any",
      "chat.date": "Give the model today's date",
      "chat.effacer": "Clear",
      "chat.exporter": "Export as markdown",
      "chat.note": "Nothing is sent anywhere but NIM, through the local server.",
      "chat.conversation": "Conversation",
      "chat.votre.message": "Your message",
      "chat.saisie.ph": "Your message (Enter to send, Shift+Enter for a new line)",
      "chat.envoyer": "Send",
      "chat.regenerer": "Regenerate",
      "chat.choisir": "Choose a model (load the catalogue if you need to).",
      "groupe.manuels": "Typed by hand",
      "groupe.ok": "Models that answered in the last test",
      "groupe.catalogue": "Catalogue (probably chat)",
      "groupe.autres": "Other models",
      "select.vide": "Load the catalogue or run a test",
      "select.saisir": "Type an id…",
      "prompt.identifiant": "Model id (e.g. meta/llama-3.3-70b-instruct)",
      "role.vous": "you",
      "role.modele": "model",
      "raisonnement.resume": "Model reasoning",
      "stats.ttft": "TTFT {ms} ms",
      "stats.duree": "duration {ms} ms",
      "stats.tps": "{tps} tok/s",
      "stats.estime": " (estimated)",
      "stats.tokens": "{nombre} output tokens",
      "stats.caracteres": "{nombre} characters",
      "stats.fin": "finish: {raison}",
      "stats.interrompu": "stopped by the user",
      "erreur.generique": "ERROR",
      "erreur.eol.annoncee": "end of life announced for {date}",
      "erreur.reessayer": "retry in {secondes} s",
      "bouton.changer.modele": "Change model",
      "bouton.reessayer": "Retry",

      // -------------------------------------------------------- comparison
      "comp.titre": "Models to compare",
      "comp.aide":
        "The same prompt goes to every checked model, as a single question with no history. The rate limiter still applies: beyond the concurrency set in the test tab, requests wait their turn.",
      "comp.cocher.ok": "Check the models that answered",
      "comp.comparaison": "Comparison",
      "comp.prompt.label": "Prompt to compare",
      "comp.saisie.ph": "The prompt sent to every checked model (Enter to run)",
      "comp.lancer": "Compare",
      "comp.vide": "No model checked.",
      "comp.liste.vide": "Run a test or load the catalogue to pick models.",
      "comp.aria.comparer": "Compare {modele}",
      "comp.estimation": "{modeles} model(s) checked → {requetes} request(s) to NIM, {concurrence} at a time at most.",
      "comp.attente": "waiting for a slot",
      "comp.attente.secondes": "{etiquette}… {secondes} s",
      "comp.encours": "running",
      "comp.termine": "finished",
      "comp.agrandir": "Enlarge {modele}",
      "comp.reduire": "Shrink {modele}",
      "comp.masquer": "Hide {modele}",
      "comp.afficher": "Show {modele}",
      "comp.tout.afficher": "Show all",
      "comp.tout.afficher.nombre": "Show all ({nombre} hidden)",
      "comp.rien.exporter": "Nothing to export: run a comparison first.",

      // ------------------------------------------------------ page to read
      "url.etiquette": "Reference page (optional)",
      "url.charger": "Load",
      "url.retirer": "Remove",
      "url.vide": "No page loaded.",
      "url.saisissez": "Type an address.",
      "url.lecture": "Reading…",
      "url.chargee": "Page loaded: {titre} — {caracteres} characters",
      "url.tronquee": " (truncated)",
      "url.refusee": "Rejected: {erreur}",

      // ---------------------------------------------------------- history
      "hist.titre": "Saved runs",
      "hist.aide":
        "Kept in `results/runs.json`, with no key anywhere in them. Click a run to show its results in the table.",
      "hist.vide": "No run saved yet.",
      "hist.resume": "{ok} OK / {total} tested",
      "hist.outils": "tools checked",
      "hist.requetes": "{nombre} requests",
      "hist.afficher": "Show",
      "hist.erreur": "Loading the run: {erreur}",

      // --------------------------------------------------------- markdown
      "md.conversation": "# NIM Lab conversation",
      "md.comparaison": "# NIM Lab comparison",
      "md.modele": "- Model: ",
      "md.date": "- Date: ",
      "md.systeme": "- System prompt: ",
      "md.temperature": "- Temperature: ",
      "md.maxtokens": "- max_tokens: ",
      "md.sanslimite": "no limit",
      "md.titre.vous": "## You",
      "md.titre.modele": "## Model",
      "md.prompt": "## Prompt",
      "md.raisonnement": "Reasoning",
      "md.vide": "_(empty)_",

      // -------------------------------------------------------- transport
      "erreur.http": "HTTP error {statut}",
      "erreur.inconnue": "unknown error",
      "flux.indisponible": "streaming is not available in this browser",
      "acces.refuse": "Access denied: reopen this page with the ?token=… printed when the server started.",
      "serveur.injoignable": "Server unreachable: {erreur}",

      // ------------------------------------------------- server verdicts
      "verdict.ok": "OK",
      "verdict.eol": "RETIRED",
      "verdict.not_found": "NOT FOUND",
      "verdict.auth": "KEY REJECTED",
      "verdict.rate_limited": "RATE LIMITED",
      "verdict.silent": "SILENT",
      "verdict.server_error": "SERVER ERROR",
      "verdict.network": "NETWORK",
      "verdict.bad_request": "REQUEST REFUSED",
      "verdict.bad_stream": "BAD STREAM",
      "verdict.stopped": "STOPPED",
      "verdict.no_key": "KEY MISSING",

      // ------------------------------------- messages written by the server
      "msg.accepted": "answer accepted",
      "msg.eol": "model retired from the catalogue (end of life)",
      "msg.not_found": "model not found on this endpoint",
      "msg.auth": "API key rejected, or no access to this model",
      "msg.rate_limited": "request ceiling reached",
      "msg.rate_limited.retry": "request ceiling reached — retry in {secondes} s",
      "msg.bad_request": "request refused ({statut})",
      "msg.server_error": "upstream service error ({statut})",
      "msg.silent": "no token received before the timeout",
      "msg.bad_stream": "the model closed the stream without sending a token",
      "msg.limiteur.sature": "local request budget saturated; try again in a moment",
      "msg.reseau.sans.reponse": "no HTTP response (connection or headers) before the timeout",
      "msg.flux.erreur": "error inside the stream",
      "msg.flux.sans.contenu": "stream received with no content and no reasoning",
      "msg.hors.sse": "response received but not in SSE format (no usable event)",
      "msg.flux.vide": "empty stream: not one byte before it closed",
      "msg.repond": "answers",
      "msg.repond.raisonnement": "answers with reasoning only (reasoning_content)",
      "msg.repond.interrompu": "answers (read cut short)",
      "msg.repond.coupe": "answers (stream cut before the end)",
      "msg.outil.ignore": "tool check skipped: the model does not answer",
      "msg.annule.avant.envoi": "check cancelled before it was sent",
      "msg.outil.annule": "tool check cancelled before it was sent",
      "msg.outil.non.json": "response is not JSON",
      "msg.outil.sans.appel": "no tool_call",
      "msg.outil.sans.appel.texte": "no tool_call; text returned instead: {extrait}",
      "msg.outil.mauvais.nom": "unexpected tool: {nom}",
      "msg.outil.args.illisibles": "arguments that do not decode as JSON",
      "msg.outil.args.pas.objet": "JSON arguments that are not an object",
      "msg.outil.bien.forme": "well-formed tool_call",
      "msg.stockage.hors.windows":
        "remembering refused outside Windows: no system encryption reachable without a dependency, and a key in the clear on disk is not acceptable",

      // ----------------------------------------- local API errors, by code
      "erreur.busy": "Rate limiter saturated, try again in a moment.",
      "erreur.run_active": "A run is already in progress.",
      "erreur.upstream": "The upstream service is unreachable or unreadable.",
      "erreur.not_found": "Not found.",
      "erreur.missing_token": "Access token required.",
      "erreur.bad_token": "Access token rejected.",
      "erreur.no_key": "No API key set.",
      "erreur.not_allowed": "Request refused by the local server.",
      "erreur.internal": "Internal error in the local server.",

      // ------------------------------ page reading refusals (webfetch.py)
      "erreur.url.vide": "Empty address.",
      "erreur.url.schema": "Scheme not allowed: {scheme} — http or https only.",
      "erreur.url.sans.hote": "Address has no host name.",
      "erreur.url.identifiants": "Credentials in the address are not accepted.",
      "erreur.url.port": "Invalid port in the address.",
      "erreur.url.hote.introuvable": "Host not found: {host}.",
      "erreur.url.privee":
        "Local or private address refused ({ip}): the reader only goes out to the public internet.",
      "erreur.url.type.contenu": "Content type not allowed: {type} — text only.",
      "erreur.url.statut": "The page answered {status}.",
      "erreur.url.injoignable": "Page unreachable: {reason}.",
      "erreur.url.delai": "The page did not answer in time.",

      // ----------------------------- familles et raisons (codes serveur)
      "famille.chat": "chat",
      "famille.embeddings": "embeddings",
      "famille.rerank": "rerank",
      "famille.garde-fou": "guardrail",
      "famille.vision": "vision",
      "famille.document": "document",
      "famille.traduction": "translation",
      "famille.audio": "audio",
      "famille.image": "image",
      "famille.vidéo": "video",
      "famille.science": "science",
      "famille.autre": "other",

      "raison.chat.force": "forced to count as a chat model",
      "raison.chat.suppose": "assumed conversational (no non-chat pattern)",
      "raison.embeddings": "embeddings model",
      "raison.rerank": "reranking model",
      "raison.retriever": "retrieval model",
      "raison.garde-fou": "guardrail / safety model",
      "raison.topic": "topic control",
      "raison.jailbreak": "jailbreak detection",
      "raison.clip": "image / text encoder",
      "raison.encodeur-visuel": "visual encoder",
      "raison.ocr": "text recognition",
      "raison.document": "document analysis",
      "raison.tableau": "table analysis",
      "raison.graphique": "chart analysis",
      "raison.traduction": "translation model",
      "raison.traduction-parole": "speech / text translation",
      "raison.audio": "audio model",
      "raison.transcription": "audio transcription",
      "raison.tts": "speech synthesis",
      "raison.animation": "facial animation",
      "raison.image": "image generation",
      "raison.image3d": "image / 3D generation",
      "raison.video": "video / world model",
      "raison.profondeur": "depth estimation",
      "raison.segmentation": "segmentation",
      "raison.detection": "object detection",
      "raison.molecule": "molecular model",
      "raison.docking": "molecular docking",
      "raison.proteine.repliement": "protein folding",
      "raison.proteine.conception": "protein design",
      "raison.proteine": "protein model",
      "raison.genome": "genomic model",
      "raison.meteo": "weather model",

      // --------------------------------- verdicts du test d'outil
      "outil.verdict.ok": "TOOL OK",
      "outil.verdict.invalid_args": "INVALID ARGUMENTS",
      "outil.verdict.wrong_name": "WRONG TOOL",
      "outil.verdict.no_call": "NO TOOL CALL",
      "outil.verdict.error": "ERROR",
      "outil.verdict.skipped": "NOT TESTED",

      // ------------------------------- nos propres finish_reason
      "fin.timeout": "timed out",
      "fin.stream_cut": "stream cut"
    }
  };

  let courante = DEFAUT;

  /** Langue retenue : choix mémorisé, sinon celle du navigateur. */
  function detecter() {
    let memorisee = null;
    try {
      memorisee = window.localStorage.getItem(CLE_STOCKAGE);
    } catch (err) {
      memorisee = null;
    }
    if (LANGUES.indexOf(memorisee) !== -1) return memorisee;
    const navigateur = (window.navigator.language || "").toLowerCase();
    return navigateur.indexOf("fr") === 0 ? "fr" : "en";
  }

  function langue() {
    return courante;
  }

  /** Change la langue, la mémorise et retraduit la page. */
  function definir(code) {
    if (LANGUES.indexOf(code) === -1) return courante;
    courante = code;
    try {
      window.localStorage.setItem(CLE_STOCKAGE, code);
    } catch (err) {
      /* navigation privée, stockage bloqué : le choix vaut pour la session */
    }
    document.documentElement.lang = code;
    appliquer();
    return courante;
  }

  /** Texte de `cle` dans la langue courante, `{nom}` remplacé par `params`. */
  function t(cle, params) {
    const table = TEXTES[courante] || TEXTES[DEFAUT];
    let valeur = table[cle];
    if (valeur === undefined) valeur = TEXTES[DEFAUT][cle];
    if (valeur === undefined) return cle;
    if (!params) return valeur;
    return valeur.replace(/\{(\w+)\}/g, function (entier, nom) {
      return Object.prototype.hasOwnProperty.call(params, nom) ? String(params[nom]) : entier;
    });
  }

  /** Vrai si la clé existe dans la langue courante ou en repli. */
  function existe(cle) {
    const table = TEXTES[courante] || TEXTES[DEFAUT];
    return table[cle] !== undefined || TEXTES[DEFAUT][cle] !== undefined;
  }

  /* Écrit un texte dans un élément en transformant `ceci` en <code>ceci</code>,
   * sans jamais passer par innerHTML. */
  function ecrire(element, valeur) {
    if (valeur.indexOf("`") === -1) {
      element.textContent = valeur;
      return;
    }
    element.textContent = "";
    valeur.split("`").forEach(function (morceau, index) {
      if (!morceau) return;
      if (index % 2 === 1) {
        const code = document.createElement("code");
        code.textContent = morceau;
        element.appendChild(code);
      } else {
        element.appendChild(document.createTextNode(morceau));
      }
    });
  }

  const ATTRIBUTS = [
    ["data-i18n-placeholder", "placeholder"],
    ["data-i18n-title", "title"],
    ["data-i18n-aria-label", "aria-label"]
  ];

  /** Retraduit tout ce que le HTML a balisé. */
  function appliquer(racine) {
    const zone = racine || document;
    zone.querySelectorAll("[data-i18n]").forEach(function (element) {
      ecrire(element, t(element.getAttribute("data-i18n")));
    });
    ATTRIBUTS.forEach(function (paire) {
      zone.querySelectorAll("[" + paire[0] + "]").forEach(function (element) {
        element.setAttribute(paire[1], t(element.getAttribute(paire[0])));
      });
    });
  }

  courante = detecter();
  document.documentElement.lang = courante;

  window.I18N = {
    LANGUES: LANGUES,
    t: t,
    existe: existe,
    langue: langue,
    definir: definir,
    appliquer: appliquer
  };
})();
