# Mini défis Hilo (Hilo Mini Challenge)

[![Validate](https://github.com/ErkoreBlack/Hilo-Mini-Challenge/actions/workflows/validate.yml/badge.svg)](https://github.com/ErkoreBlack/Hilo-Mini-Challenge/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

🇬🇧 [English version](README.md)

Une intégration complémentaire à [dvd-dev/hilo](https://github.com/dvd-dev/hilo).
Elle lance des **mini défis Hilo** pendant les heures de pointe habituelles (matin 6 h à 10 h, soir 16 h à 20 h),
seulement quand **aucun vrai défi Hilo** n'est en cours ou prévu à ce moment-là. C'est une façon de garder
les mêmes habitudes (et de réduire la consommation en pointe) les jours où Hydro-Québec ne lance pas de défi.

Chaque mini défi passe par les mêmes phases que `sensor.defi_hilo` :

| Phase | Ce qui se passe |
|---|---|
| `scheduled` (Planifié) | En attente de la prochaine période |
| `pre_heat` (Préchauffe) | Chaque thermostat choisi monte de **+X °C** au-dessus de *sa propre* consigne |
| `reduction` (Réduction) | Chaque thermostat baisse de **−Y °C** sous sa propre consigne, sans jamais descendre sous le plancher (15 °C par défaut). Les appareils on/off allumés (chauffe-eau, prises…) sont **éteints** |
| `recovery` (Reprise) | Les consignes sauvegardées sont rétablies exactement, et les appareils éteints sont **rallumés** |
| `off` (Inactif) | Désactivé, ou aucune période configurée |

## Quand un mini défi NE s'exécute PAS

- `sensor.defi_hilo` est dans une phase active (`pre_cold`, `appreciation`, `pre_heat`, `reduction`, `recovery`).
- Un vrai défi listé dans `sensor.defi_hilo` → `next_events` **chevauche** la période du mini défi.
  Un vrai défi prévu *demain* ne bloque pas les mini défis d'aujourd'hui.
- Hilo est `unavailable`/`unknown` au moment où le mini défi devrait commencer (il ne démarre jamais à l'aveugle).
- Le jour n'est pas sélectionné, ou l'interrupteur est éteint.
- La date est hors saison (par défaut du **1er décembre au 31 mars**, la saison d'hiver de Hilo).
  Seuls le mois et le jour comptent, donc ça se répète chaque année. Décochez « Limiter à une saison » pour fonctionner toute l'année.

Si un vrai défi commence **pendant** un mini défi, le mini défi s'arrête immédiatement,
vos consignes sont rétablies et Hilo prend le relais.

### Températures différentes le soir

Par défaut, les deux périodes utilisent les mêmes valeurs **Préchauffe (+°C)**, **Réduction (−°C)** et
**Ne jamais descendre sous**. Ouvrez la section **Températures du soir (facultatif)** des réglages et cochez
**Températures différentes le soir** pour donner à la période du soir ses propres valeurs, par exemple
−2 °C le soir quand tout le monde est à la maison et −3 °C le matin.
Les mini défis lancés à la main (`start_now`) utilisent les valeurs du matin.

### Appareils on/off (chauffe-eau, etc.)

Choisissez n'importe quel `switch`, `input_boolean`, `light` ou `fan` dans **Appareils on/off**. Ils restent allumés
pendant la préchauffe (pour que le chauffe-eau soit plein d'eau chaude), sont éteints au début de la réduction et
rallumés à la fin, ou immédiatement si le mini défi est arrêté. Un appareil déjà éteint n'est pas touché et
n'est **pas** rallumé ensuite. Les thermostats sont facultatifs si vous voulez seulement contrôler des appareils on/off.

Un thermostat éteint (`off`) ou indisponible au début du mini défi n'est pas touché.
Les consignes sauvegardées sont enregistrées sur le disque : si Home Assistant redémarre pendant un défi,
elles sont quand même rétablies au bon moment.

## Installation

1. Dans HACS → ⋮ → **Dépôts personnalisés**, ajoutez `https://github.com/ErkoreBlack/Hilo-Mini-Challenge` (type : Intégration), puis téléchargez-la.
   *Ou* copiez `custom_components/hilo_mini_challenge` dans le dossier `config/custom_components/` de Home Assistant
   (à côté de `custom_components/hilo`).
2. Redémarrez Home Assistant.
3. **Paramètres → Appareils et services → Ajouter une intégration → « Hilo Mini Challenge »**.
4. Choisissez `sensor.defi_hilo`, vos thermostats, les périodes et les écarts de température.
   Tout peut être modifié plus tard avec **Configurer**.

Nécessite l'[intégration Hilo](https://github.com/dvd-dev/hilo) et Home Assistant 2025.8 ou plus récent.

## Entités

Les identifiants dépendent de la langue de Home Assistant. En français :

| Entité | Description |
|---|---|
| `sensor.mini_defis_hilo_etat` | Phase actuelle. Attributs : heures de la période, `saved_setpoints` (consignes sauvegardées), `switched_off` (appareils éteints), `pending_restore` (en attente de rétablissement), `last_skip` (raison du dernier saut), `completed_count` (nombre de mini défis terminés) |
| `sensor.mini_defis_hilo_prochain_debut` | Heure de la prochaine préchauffe |
| `switch.mini_defis_hilo_mini_defis` | Active ou désactive les mini défis automatiques. L'éteindre pendant un défi rétablit les consignes |

## Actions

- `hilo_mini_challenge.start_now` : `duration` (min, 60 par défaut) et `preheat` (min, 0 par défaut).
  Lance un mini défi manuel tout de suite. Refusé si un vrai défi Hilo est en cours.
- `hilo_mini_challenge.cancel` : arrête le mini défi en cours (et rétablit les consignes),
  ou saute le prochain mini défi prévu.

## Créer vos propres automatisations

Chaque changement de phase déclenche l'événement **`hilo_mini_challenge_phase`** :

```yaml
event_type: hilo_mini_challenge_phase
data:
  entry_id: ...
  phase: reduction          # pre_heat | reduction | recovery | off
  previous_phase: pre_heat
  period: am                # am (matin) | pm (soir) | manual (manuel)
  reason: null              # rempli si arrêté : real_challenge_active, real_challenge_scheduled, cancelled, disabled
```

Voir [`examples/automations.yaml`](examples/automations.yaml) pour des automatisations qui éteignent l'échangeur d'air
pendant la réduction, envoient une notification, retardent le lave-vaisselle et n'activent les mini défis que
les jours froids.

## Notes

- Si vous rallumez un appareil à la main pendant la réduction, il reste simplement allumé.
- Si vous changez une consigne à la main pendant un mini défi, elle est remplacée par la valeur sauvegardée
  à la reprise (même comportement que les vrais défis Hilo).
- **Verrouillage pendant les défis Hilo :** si vous avez activé l'option Hilo qui verrouille les thermostats, Hilo refuse
  les changements de consigne pendant la réduction d'un vrai défi. Un mini défi rend normalement vos consignes avant
  (dès que le vrai défi est annoncé au même moment, ou au plus tard au début de sa préchauffe). Si le rétablissement
  est quand même refusé (par ex. Home Assistant a redémarré et a vu le vrai défi déjà en réduction), l'extension garde
  les valeurs et réessaie toutes les 30 s jusqu'à la fin du verrouillage. Ce qui attend est visible dans l'attribut
  `pending_restore` du capteur d'état. Les mini défis eux-mêmes ne verrouillent pas les thermostats.
- **Panne de courant / redémarrage :** les consignes sauvegardées et la phase en cours sont enregistrées sur le disque.
  Au retour de Home Assistant (même des heures plus tard, après la fin de la période), tout est rétabli. Si Hilo n'est
  pas encore reconnecté et que les thermostats sont encore `unavailable`, l'extension attend et réessaie toutes les 30 s.
- Quand un vrai défi interrompt un mini défi, les appareils on/off (chauffe-eau) sont rallumés immédiatement ;
  Hilo ou vos propres automatisations les éteignent pour la vraie réduction.
- Tests : `pip install pytest-homeassistant-custom-component && pytest` (22 tests).
