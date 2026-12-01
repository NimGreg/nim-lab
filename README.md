# NIM Lab

Outil local pour savoir, à un instant donné, quels modèles du catalogue
[build.nvidia.com](https://build.nvidia.com) répondent vraiment — puis discuter
avec l'un d'eux.

Trois choses :

1. **Test des modèles** — interroge `GET /v1/models`, trie chat / non-chat, puis
   envoie à chaque modèle sélectionné un prompt court en streaming. Mesure le
   temps jusqu'au premier jeton, la durée, un débit approximatif, et classe la
   réponse : OK, RETIRÉ (410), INTROUVABLE (404), CLÉ REFUSÉE (401/403), LIMITÉ
   (429), SILENCIEUX, ERREUR SERVEUR, FLUX INVALIDE, RÉSEAU. Test facultatif du
   *tool calling* avec un outil factice.
2. **Chat** — conversation en streaming avec le modèle choisi, statistiques par
   réponse, arrêt, régénération, export en markdown.
3. **Comparer** — le même prompt envoyé à plusieurs modèles à la fois, une
   colonne par modèle, réponses en streaming côte à côte, export en markdown.

L'interface est en français ou en anglais, au choix dans l'en-tête.

Le chat et la comparaison acceptent une **page de référence** : vous collez une
adresse, le serveur la lit et la donne à lire au modèle (voir plus bas).

Python 3.10+ et sa bibliothèque standard. Rien à installer.

## Lancement

```powershell
python app.py
```

Le serveur écoute sur `127.0.0.1:8777` (port suivant si occupé) et ouvre le
navigateur. `Ctrl+C` arrête tout.

Options : `--port 9000`, `--no-browser`, `--quiet`, `--concurrency 3`, `--rpm 30`,
`--host` et `--token` (voir « Le faire tourner ailleurs »).

## Langue de l'interface

Français ou anglais, au choix dans l'en-tête. Le choix est retenu dans ce
navigateur ; sans choix, celle du navigateur décide, et l'anglais sert de défaut
hors francophonie.

La traduction vit entièrement côté navigateur, dans `web/i18n.js`. Le serveur
n'envoie que des **codes stables** — `verdict`, `message_code`, `reason_code`,
`family`, `error.code` — et c'est le navigateur qui les traduit. Deux
conséquences qui valent le détour : un run enregistré se relit dans la langue
courante même s'il a été lancé dans l'autre, et un message venu de NIM — donc en
anglais — n'est jamais traduit à tort, puisqu'il arrive sans code.

`tests/test_i18n.py` échoue dès qu'une clé est employée sans exister, qu'une
langue prend de l'avance sur l'autre, ou qu'un code posé en Python n'a pas de
traduction. Ajouter une langue tient en deux gestes : un dictionnaire de plus
dans `i18n.js`, son code dans la liste `LANGUES`.

### Ce que le modèle, lui, reçoit

Deux cas, et la distinction n'est pas cosmétique.

**Les prompts de mesure sont en anglais, toujours.** Le test et le test de
*tool calling* envoient une phrase unique et fixe, parce qu'un résultat doit
rester comparable d'un poste à l'autre : faire dépendre la mesure d'une
préférence d'affichage, c'est se condamner à comparer deux choses différentes.
L'anglais parce que le catalogue NVIDIA est peuplé de modèles entraînés d'abord
dans cette langue, et qu'un prompt français pénalise les plus petits sans que
ce soit leur faute.

**Les consignes de conversation suivent l'interface.** La date du jour et
l'encadrement d'une page lue parlent au modèle au nom de l'utilisateur : une
conversation en anglais n'a pas à se voir injecter une phrase française. Le
navigateur annonce donc sa langue avec chaque requête de chat, et le serveur
n'accepte que `fr` ou `en` — toute autre valeur retombe sur le français plutôt
que de produire une consigne bancale.

## Clé API

Mettez `NVIDIA_API_KEY` dans l'environnement avant le lancement :

```powershell
$env:NVIDIA_API_KEY = "nvapi-..."
python app.py
```

Sinon, saisissez-la dans l'interface (champ masqué). Dans les deux cas elle
reste en mémoire du processus : jamais de journal, jamais renvoyée au
navigateur, qui n'en affiche qu'un indice, `nvapi-…XXXX`.

### La mémoriser entre deux lancements

La case **« Se souvenir de la clé sur cette machine »** écrit la clé dans un
fichier chiffré, pour ne plus la ressaisir. Le choix est explicite et le défaut
reste l'oubli à l'extinction.

Le chiffrement est délégué à Windows (DPAPI, `CryptProtectData`), avec une
entropie propre à l'application. Concrètement : le fichier n'est déchiffrable
que sous **votre compte Windows, sur cette machine, par ce programme**. Copié
ailleurs ou lu par un autre compte, il ne donne rien. Il vit dans
`%LOCALAPPDATA%\NIMLab\key.bin`, hors du dossier du projet, pour ne pas partir
dans une archive ou un dépôt par inadvertance. *Oublier la clé* le supprime.

Hors Windows, la mémorisation est **refusée** : la bibliothèque standard de
Python n'offre aucun chiffrement symétrique sérieux, et une obfuscation maison
donnerait une fausse impression de sécurité. L'interface le dit au lieu de
proposer la case.

Ce que cela ne protège pas : un programme tournant sous votre compte Windows
peut demander à DPAPI de déchiffrer ce fichier. La protection vise le vol du
fichier, la sauvegarde recopiée, le dépôt partagé — pas un poste déjà compromis.

## Sécurité du serveur local

- Écoute uniquement sur la boucle locale ; `--host` refuse toute autre adresse.
- Le relais n'accepte que deux requêtes amont, en dur : `GET /models` et
  `POST /chat/completions`, vers `https://integrate.api.nvidia.com/v1`. Le
  navigateur ne peut pas faire appeler une autre URL.
- L'en-tête `Host` doit désigner la boucle locale et le bon port (DNS
  rebinding) ; `Origin` et `Referer`, s'ils sont présents, doivent correspondre
  à l'origine locale (CSRF).
- Toute route `/api/*` exige l'en-tête `X-NIMLab-Client: 1`, qu'un formulaire
  d'un autre site ne peut pas produire.
- La page est servie avec `Content-Security-Policy: default-src 'self'` : pas de
  CDN, pas de style en ligne, aucun appel sortant depuis le navigateur.
- Les résultats enregistrés passent par un filtre qui masque tout motif
  `nvapi-…`, ainsi que l'identifiant de compte que NIM glisse dans certains
  messages d'erreur 404 (`Not found for account '…'`).

## Limiteur de débit

Le plafond gratuit observé tourne autour de 40 requêtes par minute. Ce n'est pas
une valeur documentée par NVIDIA, et elle semble s'appliquer au compte : les
valeurs par défaut (3 appels simultanés, 30 requêtes par minute) gardent une
marge. Un seul limiteur sert le test des modèles et le chat ; il respecte
`Retry-After` sur 429 en mettant tout en pause.

Avant chaque lancement, l'interface annonce le nombre de requêtes que le run va
consommer. La puce en haut à droite compte ce que **ce serveur** a envoyé sur
les 60 dernières secondes — pas ce que votre compte consomme ailleurs.

## Comparer plusieurs modèles

L'onglet *Comparer* envoie le même prompt à tous les modèles cochés, en une
question unique et sans historique. Chaque modèle a sa colonne : réponse en
streaming, raisonnement repliable, puis TTFT, durée et débit. Un modèle qui
échoue affiche son verdict (RETIRÉ, LIMITÉ, SILENCIEUX…) au lieu d'une réponse,
sans interrompre les autres.

La liste propose d'abord les modèles OK du dernier test, puis ceux saisis à la
main, puis le reste du catalogue supposé conversationnel. Le nombre de requêtes
est annoncé avant le lancement, et le limiteur reste le même que pour les tests :
avec `--concurrency 3`, trois modèles répondent à la fois et les suivants
attendent leur tour. *Arrêter* coupe toutes les colonnes encore en cours.

Chaque colonne porte deux boutons : **⤢** l'étale sur toute la largeur pour lire
une réponse longue (**⤡** la remet en place), **−** la replie à son seul titre
pour laisser la place aux autres (**+** la rouvre). Un bouton *Tout afficher*
apparaît tant qu'il reste une colonne repliée.

## Donner une page à lire

Les modèles ne savent rien après leur entraînement et n'ont pas accès au web.
Deux réponses, dans le Chat comme dans Comparer.

**La date du jour**, cochée par défaut. Sans elle, un modèle interrogé sur un
fait récent répond « cet événement n'a pas encore eu lieu », parce qu'il se
croit à son année d'entraînement. La consigne lui dit la date et lui demande
d'admettre son ignorance plutôt que de déduire.

**Une page de référence.** Collez une adresse, *Charger* : le serveur récupère
la page, en extrait le texte et le joint à la requête. En comparaison, tous les
modèles reçoivent **le même texte**, lu une seule fois — c'est ce qui rend la
comparaison honnête.

C'est la seule sortie du serveur en dehors de NIM, et elle est étroite :

- `http` et `https` uniquement ; `file:`, `data:`, `ftp:` sont refusés ;
- **toute adresse privée, locale, lien-local ou réservée est refusée**, et
  revalidée à chaque redirection : le lecteur ne peut pas servir à sonder votre
  réseau local ni `127.0.0.1` ;
- identifiants dans l'URL refusés, aucun cookie, aucun en-tête identifiant ;
- types textuels seulement, 2 Mo téléchargés au plus, 40 000 caractères gardés ;
- scripts, styles et commentaires retirés du texte.

Le texte est présenté au modèle **comme une donnée encadrée**, avec la consigne
explicite de n'obéir à aucune instruction qui s'y trouverait. Une page web est
un contenu non fiable : c'est la précaution minimale contre l'injection de
prompt. Elle réduit le risque, elle ne l'annule pas — ne faites pas lire n'importe
quoi à un modèle à qui vous donneriez ensuite des outils.

Lire une page n'utilise pas la clé NVIDIA : cette route fonctionne sans clé.

## Connecter un agent (MCP)

`mcp_server.py` expose NIM Lab en [MCP](https://modelcontextprotocol.io), le
protocole que parlent Claude Code, Claude Desktop, les agents OpenAI, OpenClaw,
Hermes et les autres harnais récents. Toujours sans dépendance : JSON-RPC sur
l'entrée et la sortie standard.

Le fichier `.mcp.json` à la racine déclare déjà le pont pour Claude Code : il
suffit d'ouvrir le projet et d'approuver le serveur à l'invite. Les autres
harnais prennent la même déclaration dans leur propre fichier de configuration.

```json
{
  "mcpServers": {
    "nimlab": {
      "command": "python",
      "args": ["C:/Apps/Nvidia NIM/mcp_server.py"]
    }
  }
}
```

Le chemin est absolu et donc propre à cette machine : adaptez-le ailleurs.

Huit outils : `status`, `models`, `models_ok`, `test_models`, `last_run`,
`read_url`, `chat`, `compare`. L'agent peut donc demander quels modèles
répondent aujourd'hui, en tester une liste, puis interroger ou comparer ceux qui
marchent. `chat` et `compare` acceptent une `url` : la page est lue une seule
fois et le même texte part vers tous les modèles.

**Tout ce que le harnais lit est en anglais** — noms d'outils, paramètres,
champs de réponse, messages d'erreur — parce que c'est une surface publique
destinée à des agents, et non du code interne. Les commentaires et les
identifiants Python du fichier restent français comme le reste du projet, et un
test vérifie que la surface publique est en ASCII pur, ce qui attrape du même
coup un accent oublié.

Les verdicts sortent en **codes** et non en libellés traduits : `ok`, `eol`,
`not_found`, `auth`, `rate_limited`, `silent`, `server_error`, `network`,
`bad_request`, `bad_stream`. Un agent branche sur un code ; la traduction des
libellés vit dans `web/i18n.js`, pour l'interface. Chaque résultat porte aussi
`message_code` quand le message vient de NIM Lab, vide quand il vient de NVIDIA.

`chat` et `compare` prennent enfin un paramètre `language` (`en` ou `fr`,
anglais par défaut) : il décide de la langue des consignes que NIM Lab ajoute
pour le modèle — la date du jour, l'encadrement d'une page lue. Le pont ne peut
pas deviner la langue de la conversation, donc il la demande.

Le pont ne contourne rien : il passe par l'API locale, avec l'en-tête client
obligatoire et le même limiteur de débit. **La clé ne sort jamais** — `etat`
renvoie l'indice `nvapi-…XXXX`, rien d'autre. Par défaut le pont se branche sur
une instance déjà lancée (port 8777) et, s'il n'en trouve pas, démarre la sienne
dans son propre processus : le harnais n'a qu'une commande à connaître.
Options : `--url` pour viser une instance précise, `--embed` pour toujours
démarrer la sienne.

## Viser un autre endpoint que le catalogue gratuit

`NIMLAB_UPSTREAM_BASE` remplace l'adresse du relais. N'importe quelle API
compatible OpenAI convient, pourvu qu'elle serve `GET /models` et
`POST /chat/completions` :

```powershell
$env:NIMLAB_UPSTREAM_BASE = "https://nim.mon-entreprise.fr/v1"; python app.py
```

Le cas qui compte : un **NIM auto-hébergé**. Les conteneurs NIM exposent la même
API, et leur usage en production relève de votre licence NVIDIA AI Enterprise,
pas des conditions d'essai du catalogue gratuit. L'outil sert alors de banc
d'essai sur votre propre infrastructure — mêmes mesures, même comparaison, sans
toucher au quota gratuit.

Le bandeau de démarrage distingue les trois cas : le vrai catalogue NVIDIA, un
relais personnalisé (signalé sans alarme), et un relais vers la boucle locale —
le seul qui affiche un avertissement, puisqu'il désigne le faux serveur de test.

## Le faire tourner ailleurs (VPS, machine distante)

Par défaut le serveur n'écoute que sur la boucle locale et n'a **aucune
authentification** : qui atteint le port se sert de votre clé NVIDIA. Pour une
machine distante, deux chemins.

### Le tunnel SSH, sans rien changer

```powershell
ssh -L 8777:127.0.0.1:8777 vous@votre-vps
```

Le serveur continue de n'écouter que sur `127.0.0.1` côté VPS, vous ouvrez
`http://127.0.0.1:8777/` chez vous, et le pont MCP se configure comme en local.
L'authentification est celle de SSH, le trafic est chiffré, le code ne bouge
pas. **C'est le plus sûr, et le plus simple.**

### L'exposer avec un jeton

Si vous préférez y accéder sans tunnel, le serveur accepte d'écouter ailleurs —
**mais seulement avec un jeton** :

```bash
export NVIDIA_API_KEY="nvapi-..."
export NIMLAB_TOKEN="un-secret-long-et-aleatoire"
python app.py --host 0.0.0.0 --rpm 30
```

Sans `NIMLAB_TOKEN`, `--host 0.0.0.0` est refusé au démarrage, avec l'explication.
Un jeton de moins de 16 caractères est refusé aussi.

- **L'interface** : ouvrez `https://votre-vps/?token=le-jeton` une fois. Le
  jeton est rangé dans ce navigateur puis **retiré de la barre d'adresse**,
  pour ne pas traîner dans l'historique ni dans un lien partagé.
- **Le pont MCP**, depuis n'importe quelle machine :
  `python mcp_server.py --url https://votre-vps --token le-jeton`
  (ou `NIMLAB_TOKEN` dans l'environnement).
- **Les résultats** restent dans `results/runs.json` sur le VPS, consultables
  par l'onglet *Historique*.

Trois points à ne pas rater :

1. **Mettez du TLS devant** (Caddy, nginx). En `http`, le jeton et vos prompts
   circulent en clair, et le jeton suffit à utiliser votre clé.
2. **DPAPI est propre à Windows** : sur un VPS Linux, la case « se souvenir de
   la clé » est indisponible et l'interface le dit. Passez par
   `NVIDIA_API_KEY`.
3. **C'est mono-utilisateur** : une clé, un historique, un jeton. Le jeton
   protège l'accès, il ne sépare pas les usagers.

## Résultats

Chaque run est horodaté et conservé dans `results/runs.json` (50 runs au plus,
sans aucune clé). L'onglet *Historique* les recharge dans le tableau. Deux
exports : les identifiants des modèles OK (presse-papiers) et le run complet en
JSON.

## Tests

Hors ligne, sans clé : un faux serveur NIM local reproduit chaque cas d'échec.

```powershell
python -m unittest discover -s tests -t .
```

Pour essayer l'interface à la main sans toucher au vrai service, lancez le faux
NIM puis l'application dans deux terminaux :

```powershell
python -m tests.fake_nim --port 8999
```

```powershell
$env:NIMLAB_UPSTREAM_BASE = "http://127.0.0.1:8999/v1"; python app.py
```

Les identifiants `fake/ok`, `fake/eol`, `fake/silent`, `fake/tool-bad`… déclenchent
chacun un comportement (`python -m tests.fake_nim` en affiche la liste). Une clé
quelconque suffit. Au démarrage, l'application prévient en gros quand le relais
est détourné.

## Conditions d'utilisation

Le catalogue hébergé de [build.nvidia.com](https://build.nvidia.com) est régi par
les [NVIDIA API Trial Terms of Service][cgu]. Lisez-les. Ce qui suit n'est pas un
avis juridique, seulement la façon dont l'outil est construit pour rester dedans.

**Votre clé, votre compte.** L'outil n'embarque aucune clé et n'en demande aucune
à l'auteur. Chacun utilise son propre compte NVIDIA, sous son propre accord avec
NVIDIA. Rien ne passe par un serveur tiers : le relais tourne sur votre machine.

**Évaluation, pas production.** Le §1.4 réserve l'API d'essai au « internal
testing and evaluation purposes, not in production ». C'est exactement ce que
fait l'outil, et c'est aussi pourquoi il ne faut rien bâtir de sérieux sur le
catalogue gratuit. Pour de la production, un NIM auto-hébergé sous licence
AI Enterprise — voir « Viser un autre endpoint que le catalogue gratuit ».

**Le limiteur est actif par défaut**, sous le plafond observé, et il respecte
`Retry-After`. Ni rafale, ni parallélisme agressif : 3 appels simultanés et
30 requêtes par minute, qu'il faut une option explicite pour relever.

**Rien n'est redistribué.** Le §4.2 interdit de distribuer ou de mettre à
disposition une quelconque partie du service ou du contenu généré. Les résultats
restent dans `results/runs.json`, sur votre machine ; les exports (presse-papiers,
JSON, markdown) sont pour vous. L'outil ne publie rien, n'appelle aucun service
tiers et n'a aucune télémétrie.

**Un run est un instantané, pas un classement.** « OK » signifie : ce modèle a
répondu, à cette minute, depuis cette machine, avec cette clé. Ce n'est pas une
mesure de la qualité d'un modèle, et pas davantage une liste officielle de
disponibilité — NVIDIA n'en publie aucune. Présenter un export comme un palmarès
des modèles NVIDIA serait faux.

**Aucun test de sécurité.** Le §4.10 interdit de sonder le service ou d'en tester
la résistance. L'outil envoie une requête de chat ordinaire par modèle, sur les
deux seules routes documentées qu'il connaisse, à un débit volontairement bas. Il
ne cherche aucune faille, ne tente pas de contourner les limites et n'énumère
rien au-delà de `GET /v1/models`, qui est l'endpoint prévu pour lister le
catalogue.

**Le point discutable, en toute franchise.** Le §2.6(h) interdit « any robot,
spider, data scrapping or extraction tool or other similar mechanism ». Un client
qui appelle les routes documentées avec la clé de son titulaire, sous le plafond,
n'est pas un extracteur de données au sens courant du terme — mais c'est la seule
clause qu'une personne raisonnable pourrait lire autrement. Si NVIDIA vous dit le
contraire, arrêtez : le §11.2 résilie l'accord de plein droit en cas de
manquement, et un compte d'essai ne se négocie pas.

**Aucune affiliation.** Ce projet n'est ni soutenu, ni approuvé, ni sponsorisé par
NVIDIA Corporation.

[cgu]: https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf

## Limites connues

- **Arrêt d'un chat avec un modèle muet.** Le bouton *Arrêter* coupe l'affichage
  et ferme la requête amont dès le jeton suivant. Si le modèle n'a encore rien
  envoyé, la requête amont reste ouverte jusqu'au délai de silence configuré :
  sous Windows, `http.client` ne permet pas d'interrompre une lecture bloquée
  depuis un autre thread.
- **Le classement chat / non-chat est une heuristique** sur le nom du modèle
  (`NON_CHAT_PATTERNS` dans `nimlab/classify.py`). Un clic sur le badge de
  catégorie reclasse un modèle à la main pour le run en cours.
- **Le débit en jetons par seconde est approximatif** quand l'API ne renvoie pas
  `usage` : il est alors estimé à quatre caractères par jeton, et l'interface
  l'indique. Mesuré le 29/11/2026 : `usage` dépend du modèle. Aucun des trente
  modèles sondés ne l'a renvoyé sur le prompt court du test, mais
  `nemotron-3.5-bolt-e4b` l'a fait sur une réponse de chat plus longue. Le
  compte est donc exact pour certains et estimé pour les autres. L'API OpenAI
  accepte `stream_options: {"include_usage": true}` pour le forcer, non
  implémenté ici faute d'avoir pu vérifier que tous les modèles l'acceptent.
- **Un verdict OK vaut pour l'instant du test**, pas pour la minute suivante.
- **Le filtre d'adresse vérifie le DNS avant la connexion**, pas pendant. Un
  nom qui changerait d'adresse entre les deux (rebinding) passerait, en `http`
  seulement : en `https`, le certificat ne suivrait pas. Préférez `https`.
- **La mémorisation de la clé ne protège pas d'un poste compromis** : DPAPI
  déchiffre pour tout programme lancé sous votre compte Windows.
- **Le prompt de test est en anglais et ne suit pas l'interface.** C'est un
  paramètre de la mesure, pas du décor : le faire varier selon une préférence
  d'affichage rendrait deux résultats incomparables pour une raison étrangère au
  modèle. Il se change dans `PROBE_PROMPT` (`nimlab/probe.py`), et le verdict ne
  dépend pas du mot renvoyé.
- **Les messages de notification ne sont pas retraduits** : celui qui est
  affiché au moment où vous changez de langue reste dans l'ancienne jusqu'au
  suivant.
- **Le refus d'une adresse arrive en anglais par MCP.** Les onze refus de
  `nimlab/webfetch.py` portent un code (`url.privee`, `url.statut`…) et les
  valeurs à glisser dans la phrase (l'IP écartée, le statut HTTP, le type de
  contenu) ; l'interface écrit la phrase dans sa langue à partir de là. Le
  message brut qui accompagne le code, lui, est un diagnostic anglais : il va au
  journal local et au pont MCP, dont toute la surface est anglaise. Un agent qui
  voudrait brancher sur la cause précise lit aujourd'hui une phrase, pas un code.
- **Un seul run à la fois** ; un second lancement renvoie une erreur 409.
- Le test ne lit que les premiers caractères de la réponse (environ 120) : assez
  pour juger, pas pour évaluer la qualité d'un modèle.
- **Aucun plafond de jetons par défaut.** Les trois champs `max_tokens` (test,
  chat, comparaison) sont vides : la requête part sans `max_tokens` et le modèle
  s'arrête quand il a fini. Le quota gratuit compte les requêtes par minute, pas
  les jetons — couper une réponse n'économise rien. Un chiffre dans le champ
  redevient un plafond, utile pour borner la durée d'un test sur trente modèles
  ou pour empêcher un modèle bavard de monopoliser un créneau. Attention aux
  modèles à raisonnement : leur raisonnement consomme ce même plafond, donc un
  `max_tokens` trop bas coupe la réponse visible (`finish_reason: "length"`).
- **Le test des modèles, lui, reste borné dans le temps.** Le délai de silence
  sert aussi de durée maximale par modèle : un modèle qui raisonne sans fin ne
  déclenche jamais un délai de silence et bloquerait le run entier. Passé ce
  délai, ou au-delà de 120 caractères de réponse ou 4000 de raisonnement, la
  sonde coupe et marque le résultat tronqué. Le chat et la comparaison, eux,
  laissent le modèle aller au bout.

## Organisation

```
app.py                point d'entrée : réglages, serveur, navigateur
nimlab/config.py      constantes, liste blanche, réglages
nimlab/keystore.py    clé en mémoire, indice, masquage
nimlab/upstream.py    relais HTTP vers NIM, lecture SSE
nimlab/classify.py    verdicts d'erreur, catégories de modèles
nimlab/ratelimit.py   concurrence + budget par minute
nimlab/probe.py       test d'un modèle, test de tool calling
nimlab/runner.py      run complet, progression, arrêt
nimlab/storage.py     historique JSON, masquage de la clé
nimlab/keyfile.py     mémorisation chiffrée de la clé (DPAPI Windows)
nimlab/webfetch.py    lecture d'une page web : garde-fous, HTML en texte
nimlab/server.py      routes HTTP, garde-fous, streaming
mcp_server.py         pont MCP pour les harnais d'agents
web/                  page unique : HTML, CSS, JS, rendu markdown maison
web/i18n.js           dictionnaire français / anglais de l'interface
tests/fake_nim.py     faux serveur NIM (tous les modes d'échec)
tests/test_mcp.py     protocole MCP et outils, contre le faux NIM
tests/test_webfetch.py  garde-fous d'URL, extraction, encadrement du document
tests/test_i18n.py    parité des langues, clés employées, codes traduits
```

## Licence

Apache-2.0 : le texte dans `LICENSE`, le droit d'auteur et les mentions tierces
dans `NOTICE`.

Apache plutôt que MIT pour la concession de brevets explicite du §3 et la clause
de représailles qui l'accompagne : un contributeur qui attaquerait un utilisateur
sur un brevet couvrant sa propre contribution perd sa licence. Sur un outil qui
parle à l'API d'un fabricant de GPU, la protection vaut les deux fichiers
qu'elle coûte.
