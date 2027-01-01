"""
Constantes du véhicule — une seule fois, avec leur source.

Le capteur donne un POURCENTAGE entier de batterie, jamais des kWh. Tout est
calculé et affiché en % de batterie et en km. Les kWh et les euros en découlent
par la capacité, qui n'est pas connue : ils sont toujours donnés en fourchette.
"""
import reglages
import voiture

# Annoncée par le compte, ou choisie dans les réglages. Haut : capacité utile à neuf (EV Database, ADAC). Bas : la même, usée de 13 %.
# Le « SoH » de psa_car_controller n'aide pas : c'est battery.health.RESISTANCE.
CAPACITES_KWH = list(reglages.capacites(reglages.lire(), voiture.lire()["kwh"]))


def mesuree(bas, haut):
    """La capacité mesurée par les factures remplace la supposée, partout à la fois. Invraisemblable, elle est ignorée."""
    if .6 * CAPACITES_KWH[0] <= bas <= haut <= 1.15 * CAPACITES_KWH[1]:
        CAPACITES_KWH[:] = [round(bas, 1), round(haut, 1)]

# Énergie facturée en charge rapide mais perdue avant la batterie : 5 à 10 %
# selon l'ADAC (autres modèles). Pas de mesure sur cette voiture.
PERTE_CHARGE_RAPIDE = 0.07


def kwh(points):
    """Fourchette (bas, haut) en kWh pour un nombre de points de batterie."""
    return tuple(points * c / 100 for c in CAPACITES_KWH)
