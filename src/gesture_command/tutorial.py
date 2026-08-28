"""How to perform each gesture, written from the recognisers' actual thresholds.

Every instruction below is derived from the code that scores it — the swipe
distances come from ``DynamicGestureRecognizer._linear_candidate``, the circle
sweep from ``_recognize_circle``, the finger patterns from
``static.DEFAULT_DEFINITIONS`` — so practising against them is practising against
what the engine really measures.
"""

from __future__ import annotations

from typing import Any

from gesture_command.gestures.pointer import POINTER_GESTURES

#: name -> (short label, how to perform it, what the detector is measuring)
INSTRUCTIONS: dict[str, tuple[str, str, str]] = {
    "open_palm": (
        "Paume ouverte",
        "Main face caméra, les cinq doigts bien écartés et tendus.",
        "Les cinq doigts doivent être détectés comme tendus. C'est le geste d'armement.",
    ),
    "fist": (
        "Poing fermé",
        "Poing franc, pouce replié le long de l'index et non par-dessus.",
        "Les cinq doigts repliés. Pouce sur le dessus, ça ressemble à un pincement.",
    ),
    "thumbs_up": (
        "Pouce levé",
        "Pouce bien tendu vers le haut, les quatre autres doigts repliés serrés.",
        "Le pouce doit être franchement écarté de l'index, sinon le score plafonne.",
    ),
    "peace": (
        "Signe V",
        "Index et majeur tendus en V, annulaire et auriculaire repliés.",
        "Écartez bien les deux doigts. En mode curseur ce geste sert au défilement.",
    ),
    "point": (
        "Index pointé",
        "Index seul tendu, les autres doigts repliés.",
        "C'est la position qui pilote le curseur.",
    ),
    "pinch": (
        "Pincement",
        "Bout du pouce contre le bout de l'index, autres doigts détendus.",
        "En mode curseur c'est le clic gauche. Maintenir 350 ms fait un glisser-déposer.",
    ),
    "three_fingers": (
        "Trois doigts",
        "Index, majeur et annulaire tendus, auriculaire replié.",
        "L'auriculaire doit être nettement replié, sinon c'est lu comme une paume ouverte.",
    ),
    "rock": (
        "Cornes",
        "Index et auriculaire tendus, majeur et annulaire repliés.",
        "Les deux doigts du milieu doivent être bien repliés.",
    ),
    "swipe_left": (
        "Balayage gauche",
        "Un geste franc vers la gauche, environ un quart de l'image, en moins d'une seconde.",
        "Il faut de la vitesse : un mouvement lent est lu comme un glissement, pas un balayage.",
    ),
    "swipe_right": (
        "Balayage droite",
        "Un geste franc vers la droite, environ un quart de l'image, en moins d'une seconde.",
        "Ramener la main ne déclenche rien : le retour est ignoré pendant 1,6 s.",
    ),
    "swipe_up": (
        "Balayage haut",
        "Un geste franc vers le haut, environ un quart de l'image, rapidement.",
        "Le mouvement doit être nettement plus vertical qu'horizontal.",
    ),
    "swipe_down": (
        "Balayage bas",
        "Un geste franc vers le bas, environ un quart de l'image, rapidement.",
        "Le mouvement doit être nettement plus vertical qu'horizontal.",
    ),
    "circle_clockwise": (
        "Cercle horaire",
        "Dessinez un cercle complet dans le sens des aiguilles, au moins 0,5 s.",
        "Il faut presque un tour entier et revenir près du point de départ.",
    ),
    "circle_counterclockwise": (
        "Cercle antihoraire",
        "Dessinez un cercle complet dans le sens inverse des aiguilles, au moins 0,5 s.",
        "Il faut presque un tour entier et revenir près du point de départ.",
    ),
    "push": (
        "Pousser",
        "Avancez la main vers la caméra sans bouger latéralement.",
        "La main doit grossir d'au moins un quart. Restez centré.",
    ),
    "pull": (
        "Tirer",
        "Reculez la main loin de la caméra sans bouger latéralement.",
        "La main doit rétrécir d'au moins un quart. Restez centré.",
    ),
    "raise_hand": (
        "Monter la main",
        "Montez la main lentement et régulièrement, sur environ un quart de l'image.",
        "Volontairement lent : trop rapide, c'est lu comme un balayage vers le haut.",
    ),
    "lower_hand": (
        "Descendre la main",
        "Descendez la main lentement et régulièrement, sur environ un quart de l'image.",
        "Volontairement lent : trop rapide, c'est lu comme un balayage vers le bas.",
    ),
    "move_left_right": (
        "Glissement vers la droite",
        "Déplacez la main vers la droite lentement, sur environ un quart de l'image.",
        "Version lente du balayage droite.",
    ),
    "move_right_left": (
        "Glissement vers la gauche",
        "Déplacez la main vers la gauche lentement, sur environ un quart de l'image.",
        "Version lente du balayage gauche.",
    ),
    "wrist_rotate": (
        "Rotation du poignet",
        "Pivotez le poignet d'environ 45° sans déplacer la main.",
        "Le centre de la main doit rester en place.",
    ),
    "two_hands_spread": (
        "Deux mains écartées",
        "Les deux mains ouvertes, écartées l'une de l'autre.",
        "Les deux mains doivent être visibles en même temps.",
    ),
    "stop": (
        "STOP",
        "Deux poings tenus une seconde.",
        "Geste de sécurité réservé : met le moteur en pause immédiatement.",
    ),
}

DEFAULT_INSTRUCTION = (
    "Geste personnalisé",
    "Reproduisez l'enregistrement effectué pour ce geste.",
    "Geste enregistré : comparé à vos échantillons.",
)


def tutorial_catalog(
    gestures: list[dict[str, Any]],
    mappings: dict[str, str],
    reserved: set[str],
) -> list[dict[str, Any]]:
    """Merge the gesture registry with instructions and the action each one runs."""
    catalog = []
    for gesture in gestures:
        name = str(gesture["name"])
        label, howto, detail = INSTRUCTIONS.get(name, DEFAULT_INSTRUCTION)
        catalog.append(
            {
                "name": name,
                "label": label,
                "howto": howto,
                "detail": detail,
                "kind": gesture["kind"],
                "enabled": bool(gesture["enabled"]),
                "threshold": gesture["confidence_threshold"],
                "dwell_ms": gesture["dwell_ms"],
                "action": mappings.get(name),
                "reserved": name in reserved,
                "pointer_gesture": name in POINTER_GESTURES,
            }
        )
    return catalog
