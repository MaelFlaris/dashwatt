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
