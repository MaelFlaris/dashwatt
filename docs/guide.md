# Guide DashWatt

## Compte

| Action | Effet |
|---|---|
| Rester connecté | Enregistre les identifiants pour la reconnexion automatique |
| Se déconnecter, conserver les trajets | Supprime l'accès, garde l'historique |
| Se déconnecter, tout supprimer | Supprime définitivement compte, trajets, factures et réglages |
| Changer de compte | Archive séparément les trajets du compte précédent |

Si la connexion automatique échoue, par exemple à cause d'un captcha, les réglages proposent une connexion manuelle.

## Synchronisation

La voiture est interrogée chaque minute. L'accès est renouvelé toutes les huit heures environ.

| Situation | Comportement |
|---|---|
| Redémarrage ou coupure de courant | Reprise avec le dernier accès enregistré |
| Réseau ou constructeur indisponible | Nouvel essai après 1, 2, 5, 10, puis toutes les 30 minutes |
| Accès révoqué | Reconnexion avec les identifiants enregistrés, sinon manuelle |
| Mot de passe refusé | Arrêt des essais, pour éviter le blocage du compte |

> N'utilisez jamais les mêmes données sur deux machines en même temps : chaque renouvellement annule l'accès de l'autre.

## Alerte de recharge

Une notification est envoyée 5 minutes avant 80 %, puis à 80 % si la recharge continue. Activez-la dans les réglages de chaque appareil. HTTPS est obligatoire ; sur iPhone, ajoutez d'abord la page à l'écran d'accueil.

## Sources des valeurs

| Valeur | Source |
|---|---|
| Modèle et batterie | Compte constructeur |
| Autonomie, batterie à l'arrivée | Consommation des trajets enregistrés |
| Durée de recharge | Recharges rapides enregistrées |
| Tarif des bornes rapides | Tarif publié des réseaux utilisés, sinon 0,55 €/kWh estimé |
| Tarif de recharge lente | Tarif réglementé de l'électricité |
| Météo passée | Département le plus fréquenté |

Tant que l'historique est insuffisant, les valeurs par défaut de la e-208 s'appliquent.

Si la voiture ne partage pas sa position, le tarif estimé s'applique et le département vient des fichiers importés. Batterie et tarif se corrigent dans les réglages.

## Import de données

**Historique de plus de 60 jours** : export CSV des trajets de l'application mobile, en français.

**Factures de recharge** : CSV séparé par des points-virgules.

```
date;debut;fin;reseau;lieu;code_postal;energie_kwh;cout_eur
01/03/2030;10:00:00;10:30:00;Ionity;Aire de repos;38000;20.5;8.00
```

Hors de France, ajoutez une colonne `pays` ou préfixez le code postal : `CH-1000`.

**Adresses précises du calculateur** : à télécharger par département, ici Paris et le Rhône.

```sh
docker compose exec dashwatt /calculs/bin/python cartes/rues.py 75 69
```

## Proxy authentifié

Avec Authelia ou oauth2-proxy, définissez `DASHWATT_PROXY_SECRET` (32 caractères minimum). Le proxy doit le transmettre à chaque requête dans l'en-tête `X-DashWatt-Proxy`.

Définissez aussi `DASHWATT_UTILISATEURS` : comptes autorisés. Obligatoire, sauf si un mot de passe est défini. Le proxy transmet le nom du compte dans l'en-tête `Remote-User` et supprime celui envoyé par le navigateur. Avec Traefik : `authResponseHeaders: [Remote-User]`.

L'authentification se fait alors entièrement dans le proxy. Une session ouverte suffit pour lire et pour agir, suppression comprise : protégez-la par un second facteur.

Deux protections supplémentaires, facultatives :

- `DASHWATT_CONFIRMATION` : mot de passe redemandé avant une action sensible.
- `DASHWATT_MOT_DE_PASSE` : mot de passe de la page, demandé sur chaque appareil tous les 30 jours.

## Actions sensibles

La connexion au compte, la déconnexion, la suppression, la restauration, l'import d'un fichier, les réglages et l'ajout d'un appareil demandent le mot de passe `DASHWATT_CONFIRMATION`, à défaut `DASHWATT_MOT_DE_PASSE`, si l'un des deux est défini. Chaque confirmation vaut pour une action, pendant 2 minutes. Après 10 erreurs, l'adresse concernée est bloquée 15 minutes.

Une connexion manuelle est refusée si le compte ne contient pas la voiture suivie : les trajets de deux comptes ne se mélangent pas.

Une alerte appartient au compte qui l'a activée. Chaque appareil gère son propre abonnement ; les autres se retirent depuis les réglages. Un compte retiré de `DASHWATT_UTILISATEURS` ne reçoit plus d'alerte.

Les actions sont consignées dans `/donnees/actions.log` : date, compte, action, résultat. La lecture des données y figure une fois par heure et par adresse.

## Corbeille

Les données supprimées et les fichiers remplacés restent 7 jours dans `/donnees/corbeille`. Après une suppression complète, les réglages proposent la restauration. L'accès au compte n'est jamais conservé.

Suppression immédiate :

```sh
docker compose exec dashwatt rm -r /donnees/corbeille
```

## Sauvegarde

```sh
docker compose stop
docker compose cp dashwatt:/donnees ./sauvegarde
docker compose start
```

La sauvegarde contient l'accès au compte : ne la partagez pas.

## Diagnostic

```sh
docker compose logs --tail 50
```

Ne joignez jamais `config.json` à un ticket.

## Développement

| Dossier | Contenu |
|---|---|
| `moteur/` | Connexion, synchronisation, alertes, serveur web |
| `analyse/`, `calcul/` | Calculs |
| `cartes/` | Bornes, météo, routes, trafic |
| `site/` | Interface |
| `tests/` | Tests et conducteurs fictifs |

```sh
pip install -r requirements.lock pytest
python -m pytest -q tests
python outils/verifier.py    # aucune donnée privée avant un envoi
```

Tests de l'interface et de la synchronisation : instructions en tête de `tests/page.js`, `tests/commentaires.js` et `tests/dans_image.py`.
