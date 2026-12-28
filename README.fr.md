# Eaux de Marseille — Intégration Home Assistant

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/default)
[![Release](https://img.shields.io/github/v/release/EnO33/eaux-marseille-ha)](https://github.com/EnO33/eaux-marseille-ha/releases)
[![Tests](https://github.com/EnO33/eaux-marseille-ha/actions/workflows/tests.yml/badge.svg)](https://github.com/EnO33/eaux-marseille-ha/actions/workflows/tests.yml)
[![Niveau de qualité : gold](https://img.shields.io/badge/quality--scale-gold-yellow.svg)](https://developers.home-assistant.io/docs/core/integration-quality-scale)
[![Licence : MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

🇬🇧 [Read in English](README.md)

Intégration Home Assistant non officielle pour les portails clients des trois fournisseurs d'eau du bassin marseillais. Malgré le chevauchement géographique, chaque fournisseur opère son propre portail et dessert des communes différentes :

- **Société des Eaux de Marseille (SEM)** — Ventabren, Bandol, Vitrolles, Trets, Fuveau, Cabriès, Bouc-Bel-Air, Le Puy-Sainte-Réparade, Forcalquier et autres communes périphériques — [`espaceclients.eauxdemarseille.fr`](https://espaceclients.eauxdemarseille.fr)
- **Eau de Marseille Métropole (SEMM)** — Marseille même, La Ciotat, Cassis, Carnoux, Carry-le-Rouet, Allauch, Marignane, Septèmes-les-Vallons, Gémenos et autres — [`espaceclients.eaudemarseille-metropole.fr`](https://espaceclients.eaudemarseille-metropole.fr)
- **Vivaigo** — Salon-de-Provence, Berre-l'Étang, Lambesc, Eyguières, Pélissanne, Velaux, Rognac, Sénas, Lançon-de-Provence et le pays salonais/berrois — [`espaceclients.vivaigo.fr`](https://espaceclients.vivaigo.fr)

Les trois fournisseurs partagent la même infrastructure technique (opérée par SOMEI/Veolia), c'est pourquoi cette intégration unique gère les trois — vous choisissez le vôtre dans un menu déroulant lors de la configuration.

L'intégration récupère votre consommation d'eau depuis le portail choisi toutes les heures et l'expose sous forme de capteurs Home Assistant, ainsi que des statistiques mensuelles compatibles avec le tableau de bord Énergie.

> Ce projet n'est pas affilié à Société des Eaux de Marseille, Eau de Marseille Métropole, Vivaigo ou SOMEI, ni sponsorisé par eux.

---

## Fonctionnalités

- Configuration via l'interface Home Assistant — pas de YAML
- Supporte SEM, SEMM et Vivaigo via une seule intégration (sélecteur de fournisseur dans le formulaire)
- 13 capteurs par contrat (consommation, index compteur, moyenne journalière, périodes de facturation)
- Un appareil par contrat, avec le fournisseur, le numéro de série du compteur et son mode de relève (télérelevé ou non)
- Import des statistiques mensuelles historiques depuis 2024 — compatible avec le tableau de bord Énergie de HA
- Rafraîchissement automatique toutes les heures avec retry/backoff sur erreurs transitoires
- Flux de réauthentification quand le mot de passe du portail change — plus besoin de supprimer/recréer l'intégration
- Sécurisé : redirections cross-origin refusées (protection contre les fuites de type CVE-2018-18074)
- Traductions française et anglaise
- Niveau de qualité Home Assistant **Gold** (toutes les règles requises remplies ; 98 % de couverture de tests)

## Capteurs

| Entité | Description | Unité |
|---|---|---|
| `sensor.eaux_de_marseille_<contrat>_mois_en_cours` | Consommation du mois en cours | m³ |
| `sensor.eaux_de_marseille_<contrat>_mois_en_cours_litres` | Consommation du mois en cours | L |
| `sensor.eaux_de_marseille_<contrat>_annee_en_cours` | Consommation depuis le début de l'année | m³ |
| `sensor.eaux_de_marseille_<contrat>_index_compteur` | Index du compteur (facturé) | m³ |
| `sensor.eaux_de_marseille_<contrat>_index_compteur_precis` | Index précis du compteur (au litre, `total_increasing`) | m³ |
| `sensor.eaux_de_marseille_<contrat>_moyenne_journaliere` | Moyenne journalière | m³ |
| `sensor.eaux_de_marseille_<contrat>_dernier_releve` | Dernière consommation facturée | m³ |
| `sensor.eaux_de_marseille_<contrat>_dernier_releve_litres` | Dernière consommation facturée | L |
| `sensor.eaux_de_marseille_<contrat>_date_du_dernier_releve` | Date du dernier relevé facturé | — |
| `sensor.eaux_de_marseille_<contrat>_duree_de_la_periode` | Nombre de jours dans la dernière période | j |
| `sensor.eaux_de_marseille_<contrat>_releve_precedent` | Avant-dernière consommation facturée | m³ |
| `sensor.eaux_de_marseille_<contrat>_date_du_releve_precedent` | Date du relevé précédent | — |
| `sensor.eaux_de_marseille_<contrat>_nombre_de_releves` | Nombre total de relevés disponibles | — |

Les deux dates de relevé sont des capteurs de type date de Home Assistant (affichées au format de date de votre langue ; l'état reste `AAAA-MM-JJ`), et la durée de la période est une durée en jours.

Une **statistique externe mensuelle** est également importée sous l'identifiant `eaux_marseille:monthly_consumption_<contrat>` — utilisable dans les cartes `statistics-graph` et le tableau de bord Énergie.

La **consommation journalière** est également disponible : une **statistique externe journalière** sous `eaux_marseille:daily_consumption_<contrat>` et un index compteur précis mis à jour au jour le jour (à J-1 en général). Elle provient du graphe `JOURNEE` du portail web sur les contrats qui l'exposent (compteurs communicants), et — pour les contrats que le portail web garde en mensuel (**SEM, SEMM et Vivaigo**) — elle est récupérée automatiquement depuis le backend de l'application mobile du fournisseur. Dans les deux cas, aucune configuration supplémentaire n'est nécessaire ; les contrats sans aucune source journalière conservent le comportement mensuel.

> **Statistiques externes vs entités.** Les identifiants `eaux_marseille:…` ci-dessus (avec le `:`) sont des *statistiques externes*, pas des entités. Elles apparaissent dans les sélecteurs de **statistiques** — la source d'eau du tableau de bord Énergie et la carte `statistics-graph` — mais **pas** dans le sélecteur d'*entités* classique proposé à l'ajout de la plupart des cartes, ni dans l'onglet Historique. Pour les afficher depuis l'interface, utilisez une carte `statistics-graph` (son sélecteur liste les statistiques) ou collez l'identifiant en YAML. Si une carte demande une *entité*, utilisez plutôt une des lignes `sensor.…` — en particulier `…_index_compteur_precis`, un capteur d'eau `total_increasing` qui fait aussi directement office de source d'eau pour le tableau de bord Énergie.

## Cas d'usage

### Suivre l'eau dans le tableau de bord Énergie

L'usage le plus courant. Une fois l'intégration configurée :

1. Allez dans **Paramètres → Tableaux de bord → Énergie**
2. Ajoutez une **Source d'eau** dans le bloc Consommation d'eau
3. Choisissez la statistique importée `eaux_marseille:monthly_consumption_<contrat>`
4. Vous pouvez optionnellement renseigner un prix au m³ pour suivre le coût

Vous obtiendrez l'historique mensuel (depuis 2024) et le mois en cours en temps réel, côte à côte avec l'électricité et le gaz si vous les suivez aussi.

### Alerte sur la consommation mensuelle

Déclenche une notification quand le mois en cours dépasse votre moyenne. Exemple d'automatisation :

```yaml
alias: "Eau : consommation mensuelle au-dessus de la moyenne"
trigger:
  - platform: numeric_state
    entity_id: sensor.eaux_de_marseille_<contrat>_mois_en_cours
    above: 12  # à ajuster selon votre consommation mensuelle typique en m³
action:
  - service: notify.mobile_app_<votre_telephone>
    data:
      title: "Alerte eau"
      message: >-
        La consommation mensuelle est de {{ states('sensor.eaux_de_marseille_<contrat>_mois_en_cours') }} m³,
        au-dessus du seuil de {{ 12 }} m³.
```

### Consommation du jour

Le portail n'expose pas la consommation journalière directement, mais vous pouvez la dériver de l'index du compteur. Exemple de capteur template dans `configuration.yaml` :

```yaml
template:
  - sensor:
      - name: "Consommation eau aujourd'hui"
        unit_of_measurement: "L"
        device_class: water
        state_class: total_increasing
        state: >-
          {% set now = states('sensor.eaux_de_marseille_<contrat>_index_compteur') | float(0) %}
          {% set start = states.sensor.eaux_de_marseille_<contrat>_index_compteur.attributes.last_changed | as_local %}
          {{ ((now - start) * 1000) | round(0) }}
```

(À remettre à 0 à minuit via une automatisation quotidienne qui sauvegarde l'index de la veille.)

### Graphique de tendance long terme

Ajoutez une carte `statistics-graph` sur un dashboard :

```yaml
type: statistics-graph
title: Consommation d'eau (mensuelle)
entities:
  - eaux_marseille:monthly_consumption_<contrat>
period: month
stat_types:
  - sum
days_to_show: 365
```

Cette carte lit directement la statistique externe importée — pas besoin de capteur template séparé.

## Prérequis

- Home Assistant 2026.6 ou plus récent
- Un compte actif sur l'un des trois portails clients (SEM, SEMM ou Vivaigo)
- Votre numéro de contrat (visible sur vos factures ou dans l'URL du portail après connexion)

<!-- ha-marketplace:exclude-start -->
## Installation

### Via HACS (recommandé)

Eaux de Marseille est dans le dépôt HACS par défaut, aucun dépôt personnalisé n'est nécessaire :

1. Dans Home Assistant, ouvrez **HACS → Intégrations**
2. Cherchez **Eaux de Marseille** et installez-la
3. **Redémarrez Home Assistant**
4. Continuez avec la [Configuration](#configuration)

### Installation manuelle

1. Téléchargez la dernière version depuis la [page des releases](https://github.com/EnO33/eaux-marseille-ha/releases)
2. Copiez le dossier `custom_components/eaux_marseille` dans le répertoire `config/custom_components/` de votre Home Assistant
3. **Redémarrez Home Assistant**
4. Continuez avec la [Configuration](#configuration)
<!-- ha-marketplace:exclude-end -->

## Configuration

1. Dans Home Assistant, allez dans **Paramètres → Appareils et services → ➕ Ajouter une intégration**
2. Cherchez **Eaux de Marseille**
3. Remplissez le formulaire (voir [paramètres](#parametres-de-configuration) ci-dessous)
4. Validez

L'intégration vérifie les identifiants, puis crée l'appareil et ses capteurs. Au premier lancement, les statistiques mensuelles historiques disponibles sont également importées (en arrière-plan, quelques secondes).

### Paramètres de configuration

| Champ | Obligatoire | Format | Description | Où le trouver |
|---|---|---|---|---|
| **Fournisseur d'eau** | Oui | Liste déroulante | Quel fournisseur dessert votre adresse | SEM (Ventabren, Bandol, Vitrolles, Trets…), SEMM (Marseille, La Ciotat, Cassis, Marignane…) ou Vivaigo (Salon, Berre, Lambesc, Eyguières…). Choisissez celui dont vous utilisez le portail client. |
| **Email** | Oui | Adresse e-mail | Email de connexion au portail | L'adresse utilisée sur le portail de votre fournisseur |
| **Mot de passe** | Oui | Chaîne | Mot de passe du portail | Identique au site. Stocké chiffré au repos par Home Assistant. |
| **Numéro de contrat** | Oui | Numérique (typiquement 7 chiffres) | Identifiant de votre contrat | Visible sur vos factures sous « Numéro de contrat » et dans l'URL du portail après connexion (`https://<portail>/#/dashboard/<contrat>`) |

La combinaison *(fournisseur + numéro de contrat)* sert d'identifiant unique pour l'entrée de configuration — vous ne pouvez pas ajouter deux fois le même contrat sur le même portail.

### Mise à jour des données

L'intégration interroge le portail client **une fois par heure**. Cet intervalle est volontairement conservateur : les données du portail elles-mêmes sont mises à jour peu fréquemment (la plupart des compteurs télérelèvent une à deux fois par jour, les relevés facturés sont mensuels), donc un polling plus rapide ne ferait que solliciter le portail sans rien apporter de nouveau.

Au premier ajout, l'intégration lance également un **import historique** des consommations mensuelles depuis janvier 2024, en arrière-plan, plus une série journalière quand le compteur en expose une. L'import est rejoué une fois par jour et à chaque nouveau relevé, en recalculant la série pour corriger les mois que le portail révise. Les années antérieures à l'année dernière ne sont plus révisées : elles sont récupérées une fois par démarrage de Home Assistant puis gardées en mémoire.

L'authentification réutilise un token de session mis en cache entre les polls (depuis v1.12.0). Le handshake complet en 5 étapes contre le portail n'est rejoué qu'au démarrage, ou quand le portail renvoie 401/403 (token expiré). En régime nominal la charge sur le portail est de 2 requêtes HTTP simultanées par heure et par contrat (le graphique mensuel et la série journalière). Le dernier relevé facturé et l'historique facturé, qui ne changent qu'une fois par cycle de facturation, sont rafraîchis deux fois par jour ; si ce rafraîchissement échoue, les capteurs gardent les dernières valeurs connues et le poll suivant réessaie. Le numéro de série du compteur et son mode de relève, affichés sur l'appareil, sont lus une fois au démarrage de l'intégration.

Si un poll échoue — portail KO, panne réseau, etc. — Home Assistant retentera à l'heure suivante et le capteur sera marqué `indisponible` en attendant le prochain succès.

### Réauthentification

Si vous changez votre mot de passe du portail, Home Assistant détectera l'échec d'authentification au prochain cycle de polling (≤ 1 heure) et affichera une notification. Cliquez dessus pour saisir le nouveau mot de passe — l'intégration conserve le contrat, les capteurs et les statistiques historiques.

### Reconfiguration

Si l'adresse e-mail ou le mot de passe du portail change, mettez-les à jour sans perdre l'historique des capteurs ni les statistiques importées :

1. **Paramètres → Appareils et services → Eaux de Marseille → menu ⋮ → Reconfigurer**
2. Modifiez l'adresse e-mail si besoin et saisissez le mot de passe du portail
3. Validez — l'intégration vérifie les nouveaux identifiants et recharge l'entrée en place

Le numéro de contrat et le fournisseur d'eau identifient l'entrée et ne peuvent pas être modifiés. En cas de déménagement, ajoutez le nouveau contrat comme nouvelle entrée : l'ancienne garde son historique tant que vous ne la supprimez pas.

### Plusieurs contrats

Vous pouvez ajouter l'intégration plusieurs fois, une fois par contrat. Chaque contrat devient un appareil séparé avec ses propres capteurs.

## Actions

L'intégration expose deux actions personnalisées appelables depuis des automatisations ou **Outils de développement → Actions**.

### `eaux_marseille.refresh`

Déclenche un poll immédiat du portail client pour le contrat sélectionné, sans attendre le prochain cycle d'une heure.

```yaml
action: eaux_marseille.refresh
data:
  config_entry: <à choisir dans le menu déroulant>
```

Utile pour :
- Rafraîchir manuellement après une coupure réseau
- Brancher l'intégration sur une automatisation qui tourne au moment du télérelevé

### `eaux_marseille.reimport_statistics`

Relance l'import historique des statistiques mensuelles. L'intégration actualise déjà toute la série chaque jour et à chaque nouveau relevé ; cette action le fait immédiatement, depuis janvier 2024, et signale une erreur si l'import échoue.

```yaml
action: eaux_marseille.reimport_statistics
data:
  config_entry: <à choisir dans le menu déroulant>
```

Utile pour :
- Récupérer après un signalement d'échec d'import (Réparations)
- Combler un trou dans le tableau de bord Énergie si le recorder a perdu des lignes

## Suppression

1. Dans Home Assistant, allez dans **Paramètres → Appareils et services**
2. Trouvez la carte de l'intégration **Eaux de Marseille**
3. Cliquez sur le **menu ⋮ → Supprimer**
4. (Optionnel) Pour également supprimer les statistiques historiques importées, allez dans **Outils de développement → Statistiques** et supprimez les entrées correspondant à `eaux_marseille:monthly_consumption_*`
5. (Optionnel, installation manuelle uniquement) Supprimez le dossier `custom_components/eaux_marseille`

## Dépannage

### « Impossible de se connecter au portail » lors de l'ajout

Activez les logs au niveau info en ajoutant à votre `configuration.yaml` :

```yaml
logger:
  default: warning
  logs:
    custom_components.eaux_marseille: info
```

Redémarrez Home Assistant, retentez l'ajout, puis consultez `home-assistant.log` pour les lignes `Authentication: step X/Y`. L'étape qui échoue indique s'il s'agit d'un problème réseau, d'identifiants ou côté portail.

Si **aucune** ligne `Authentication` n'apparaît, c'est que l'intégration n'est pas chargée — généralement un cache HACS. Vérifiez la version dans `/config/custom_components/eaux_marseille/manifest.json` correspond bien à la dernière release.

### Les capteurs affichent « indisponible »

Vérifiez la carte de l'intégration pour le message d'erreur. Causes courantes :
- Session du portail expirée ou mot de passe modifié → supprimez et recréez l'intégration
- Portail en panne → Home Assistant réessaiera à la prochaine actualisation
- Problème réseau → vérifiez que Home Assistant peut joindre l'hôte du portail de votre fournisseur (`espaceclients.eauxdemarseille.fr`, `espaceclients.eaudemarseille-metropole.fr` ou `espaceclients.vivaigo.fr`)

### Signaler un bug

Merci d'inclure :
- La version de Home Assistant
- La version de l'intégration (depuis `manifest.json`)
- Les lignes de log pertinentes (avec `custom_components.eaux_marseille: debug`)
- Si l'erreur survient à l'ajout ou en fonctionnement normal

[Ouvrir une issue →](https://github.com/EnO33/eaux-marseille-ha/issues)

## Fonctionnement

Les trois portails sont des SPA AngularJS reposant sur la même API REST (opérée par SOMEI/Veolia). Seuls le nom d'hôte et les credentials applicatifs intégrés diffèrent entre fournisseurs. L'authentification suit un flux en cinq étapes :

1. **GET** sur la page d'accueil du portail pour obtenir un cookie de session
2. **POST** `/webapi/Acces/generateToken` — échange une clé applicative statique (embarquée dans le bundle JS du portail) contre un token de courte durée
3. **POST** `/webapi/Utilisateur/authentification` — échange les identifiants utilisateur et le token de courte durée contre un token de session (`tokenAuthentique`)
4. **GET** `/webapi/Abonnement/getContratParDefaut/` — récupère les métadonnées du contrat par défaut
5. Le token de session est posé dans le cookie `aelToken` et un contexte sérialisé dans le cookie `AEL_CONTEXT`

Les requêtes suivantes embarquent le token de session dans l'en-tête HTTP `token`, accompagné d'un en-tête `ConversationId` régénéré à chaque requête. L'intégration utilise une `aiohttp.ClientSession` dédiée par contrat, avec son propre cookie jar, qui résout les noms d'hôte par le système d'exploitation (`ThreadedResolver`) plutôt que par le résolveur partagé de Home Assistant : ce dernier échoue sur certaines installations HAOS/Docker où les requêtes DNS directes sont bloquées.

## Sécurité

Cette intégration manipule vos identifiants du portail. En interne :
- Le mot de passe est stocké dans le config entry de Home Assistant (chiffré au repos par HA)
- Les redirections HTTP sont validées contre le nom d'hôte du portail — toute redirection hors du portail est refusée pour empêcher la fuite d'identifiants (protection contre les attaques de type CVE-2018-18074)
- Les downgrades HTTPS→HTTP sont refusés
- Toutes les requêtes API utilisent TLS

## Limitations connues

### Pas de données en temps réel

Les compteurs d'eau télérelèvent une à deux fois par jour, et le portail client agrège ces données. Il n'y a pas d'équivalent du relevé instantané d'un compteur électrique communicant — la valeur la plus fraîche que vous verrez correspond à la veille. L'intervalle de polling d'1 heure reflète le rythme de mise à jour du portail, pas une contrainte de l'intégration.

### Les credentials applicatifs peuvent changer sans préavis

L'intégration imite le bundle JavaScript du portail, y compris les `ClientId` et `AccessKey` statiques qu'il embarque. SOMEI/Veolia peut les renouveler à n'importe quel moment sans avertissement, auquel cas l'authentification commencera à échouer et une nouvelle release de l'intégration sera nécessaire avec les nouvelles clés. Si vous voyez `Token generation failed` après une configuration auparavant fonctionnelle, c'est la cause la plus probable — merci [d'ouvrir une issue](https://github.com/EnO33/eaux-marseille-ha/issues) pour qu'on mette les constantes à jour.

### Le découpage territorial entre fournisseurs peut évoluer

La liste des communes desservies par chaque fournisseur (SEM, SEMM, Vivaigo) est définie par leurs contrats de délégation de service public et est réorganisée occasionnellement. La documentation reflète la situation au moment de la release ; si vous habitez dans une commune qui vient de changer de fournisseur, il suffit de choisir le nouveau dans la liste déroulante — l'API du portail sous-jacente est partagée.

### Un seul contrat par entrée

Chaque entrée d'intégration gère un seul contrat. Si vous avez plusieurs contrats (résidence principale + secondaire par exemple), ajoutez l'intégration une fois par contrat — chacun apparaît comme un appareil séparé avec son propre historique.

### L'historique commence en 2024

L'import historique des statistiques remonte à janvier 2024 seulement. Les données antérieures ne sont pas exposées par le portail dans le format que l'intégration utilise pour le recorder.

### Le suivi du coût dans le tableau de bord Énergie est un tarif unitaire fixe

Le tableau de bord Énergie de Home Assistant prend un seul prix au m³ pour calculer le coût. Les vraies factures d'eau incluent un abonnement fixe et une tarification par tranches — le tableau de bord ne sait pas modéliser cela, donc le coût affiché est une approximation.

## Avertissement

Ce projet effectue de la rétro-ingénierie des API web des portails clients à des fins personnelles. Il n'est ni supporté, ni sponsorisé, ni endorsé par SEM, SEMM, Vivaigo ou SOMEI. Les clés applicatives embarquées dans les bundles JS publics de chaque portail sont réutilisées telles quelles — elles peuvent changer sans préavis, auquel cas l'intégration devra être mise à jour.

À utiliser à vos propres risques.

## Contribuer

Les contributions sont les bienvenues. Voir [CONTRIBUTING.md](CONTRIBUTING.md) (anglais) pour la mise en place de l'environnement de test, le style et les contrôles qualité.

Récap rapide :
1. Ouvrez une issue avant tout changement non trivial
2. Installez la stack de test complète : `pip install -r requirements_test.txt`
3. Lancez `python -m pytest tests/` et vérifiez les 49 tests passent (aucun skip)
4. Lancez `python -m ruff check`, `python -m ruff format --check`, `python -m mypy custom_components/eaux_marseille/`

## Licence

[MIT](LICENSE)
