# DashWatt

Tableau de bord auto-hébergé pour voiture électrique Peugeot, Citroën, DS, Opel ou Vauxhall. La synchronisation est automatique, à partir du compte MyPeugeot, MyCitroën, MyDS, MyOpel ou MyVauxhall.

![Accueil, consommation par longueur de trajet, vitesse de recharge](docs/apercu.png)

*Voiture et trajets fictifs.*

## Fonctions

- **Consommation mesurée** selon la vitesse, la température et la longueur des trajets
- **Calculateur de trajet** en France métropolitaine, hors Corse : batterie, relief, météo et bornes rapides
- **Recharges** : durée, coût et alerte avant 80 %
- **Historique conservé**, alors que le constructeur l'efface après 60 jours environ

## Installation

Prérequis : [Docker](https://docs.docker.com/get-docker/), 3 Go de disque et une machine allumée en permanence (Intel/AMD ou ARM, 64 bits).

```sh
git clone https://github.com/MaelFlaris/dashwatt.git
cd dashwatt
docker compose up -d --build
```

Ouvrez <http://localhost:8208> et connectez-vous avec les identifiants de votre application mobile. L'import des trajets démarre aussitôt.

Démonstration sans compte :

```sh
docker compose run --rm --build --service-ports -e DASHWATT_DEMO=1 dashwatt
```

## Accès à distance

Un proxy HTTPS et un mot de passe sont nécessaires. Créez un fichier `.env` à côté de `compose.yaml`, puis relancez `docker compose up -d` :

```sh
DASHWATT_HOTES=voiture.exemple.fr
DASHWATT_MOT_DE_PASSE=dix-caracteres-minimum
```

Exemple avec Caddy :

```
voiture.exemple.fr {
    reverse_proxy 127.0.0.1:8208
}
```

## Configuration

Toutes les variables sont facultatives.

| Variable | Rôle |
|---|---|
| `DASHWATT_HOTES` | Noms de domaine autorisés, séparés par des virgules |
| `DASHWATT_MOT_DE_PASSE` | Mot de passe de la page, 10 caractères minimum |
| `DASHWATT_PROXY_SECRET` | Remplace le mot de passe derrière un proxy authentifié |
| `DASHWATT_VIN` | Voiture à suivre, si le compte en contient plusieurs |
| `DASHWATT_CARTES` | `0` désactive les téléchargements (bornes, météo, trafic) |

Import de l'historique, factures, sauvegarde et développement : voir le [guide](docs/guide.md).

## Données et sécurité

- **Stockage local** : trajets, positions et accès au compte restent dans le volume Docker `donnees`.
- **Identifiants enregistrés en clair** si « Rester connecté » est coché. Protégez la machine et ses sauvegardes.
- **Aucun envoi de trajets ni de positions**. Seuls sortent les identifiants, vers le constructeur, et les alertes chiffrées, vers le service de notification du navigateur.
- **Lecture seule** : aucune commande n'est envoyée à la voiture.

## Limites

- **Accès non officiel** : projet sans lien avec Stellantis, qui peut modifier ou fermer l'accès à tout moment.
- **Testé avec un compte Peugeot uniquement**. Les autres marques restent à vérifier.
- **Valeurs par défaut de la e-208**, signalées comme telles, jusqu'à ce que vos mesures les remplacent.
- **Estimations** : conservez une marge avant une borne.

## Crédits

- Synchronisation : [psa_car_controller](https://github.com/flobz/psa_car_controller) (GPL-3.0)
- Routes et adresses : IGN ROUTE 500, Base Adresse Nationale
- Bornes et communes : transport.data.gouv.fr, data.gouv.fr
- Trafic : Bison Futé
- Météo : Météo-France, [Open-Meteo](https://open-meteo.com/) (CC BY 4.0)
- Relief : Copernicus DEM, © DLR e.V. 2010-2014 et © Airbus Defence and Space GmbH 2014-2018, fourni par l'Union européenne et l'ESA
- Tarifs : [Bevolt](https://www.bevolt.com/fr-fr/automobile/guides-et-conseils/guide-voiture-electrique/357691-barometre-bevolt-combien-coute-le-kwh-sur-les-bornes-de-recharge-rapide-sans-abonnement-en-decembre-2026/), [Lodmi](https://lodmi.com/tarifs-recharge-publique)
- Valeurs par défaut : [EV Database](https://ev-database.org/car/1168/Peugeot-e-208), ADAC

## Licence

DashWatt est sous licence [MIT](LICENSE), à deux exceptions près :

- **Fichiers liés à psa_car_controller**, sous [GPL-3.0](LICENSES/GPL-3.0.txt) : `moteur/connexion.py`, `moteur/greffe/sitecustomize.py`, `tests/dans_image.py`. L'image Docker inclut ce composant : sa redistribution suit la GPL-3.0.
- **Données cartographiques** : licences de leurs sources, voir Crédits.
