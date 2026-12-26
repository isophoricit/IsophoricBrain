"""Plain titles for the points and the measurements.

The files and the program use short keys (``pons_superior``). A sentence that
a person reads uses the titles kept here, in the text report and on the
measuring screen alike.
"""

from __future__ import annotations

from typing import Dict, Iterable

MEASUREMENTS: Dict[str, str] = {
    "mamillopontine_distance_mm": "Mamillopontine distance",
    "pituitary_height_mm": "Pituitary height",
    "corpus_callosum_length_mm": "Corpus callosum length",
    "tonsil_below_foramen_magnum_mm": "Tonsil position at the foramen magnum",
    "dens_above_mcrae_mm": "Dens tip and the McRae line",
    "clivo_axial_angle_deg": "Clivo-axial angle",
    "pontomesencephalic_angle_deg": "Pontomesencephalic angle",
    "suprasellar_cistern_mm": "Suprasellar cistern",
    "prepontine_cistern_mm": "Prepontine cistern",
    "pb_c2_distance_mm": "pB-C2 distance",
    "corpus_callosum_genu_thickness_mm": "Corpus callosum genu thickness",
    "corpus_callosum_height_mm": "Corpus callosum height",
    "midbrain_diameter_mm": "Midbrain diameter",
    "pons_diameter_mm": "Pons diameter",
    "midbrain_pons_ratio": "Midbrain-to-pons ratio",
    "retrocerebellar_csf_ap_mm": "Retrocerebellar CSF space, front to back",
}

POINTS: Dict[str, str] = {
    "mamillary_body_inferior": "Mamillary body, lower border",
    "pons_superior": "Pons, upper border",
    "pituitary_top": "Pituitary gland, top",
    "pituitary_bottom": "Pituitary gland, bottom",
    "cc_genu_anterior": "Corpus callosum genu, front-most point",
    "cc_splenium_posterior": "Corpus callosum splenium, rear-most point",
    "basion": "Basion (front edge of the foramen magnum)",
    "opisthion": "Opisthion (rear edge of the foramen magnum)",
    "tonsil_tip": "Cerebellar tonsil, tip",
    "dens_tip": "Dens, tip",
    "clivus_bottom": "Clivus, bottom",
    "clivus_top": "Clivus, top",
    "c2_posterior_top": "C2 body rear surface, top",
    "c2_posterior_bottom": "C2 body rear surface, bottom",
    "midbrain_anterior_near_junction": "Midbrain front surface, next to the junction with the pons",
    "midbrain_anterior_far": "Midbrain front surface, away from the junction",
    "pons_anterior_near_junction": "Pons front surface, next to the junction with the midbrain",
    "pons_anterior_far": "Pons front surface, away from the junction",
}


def measurement_title(key: str) -> str:
    """A plain title for a measurement key."""
    if key in MEASUREMENTS:
        return MEASUREMENTS[key]
    text = key
    for suffix in ("_mm", "_deg", "_ratio"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
    return text.replace("_", " ").capitalize()


def point_title(name: str) -> str:
    """A plain title for a landmark name; a name of the user's own is shown as it is."""
    return POINTS.get(name, name)


def any_title(name: str) -> str:
    """The title of a point, or else of a measurement (a gap line goes by its measurement key)."""
    return MEASUREMENTS.get(name) or point_title(name)


def listed(names: Iterable[str]) -> str:
    """Titles in one list, for the end of a sentence or a line. Titles hold commas, so semicolons part them."""
    return "; ".join(any_title(name) for name in names)


def quoted(names: Iterable[str]) -> str:
    """Titles inside a sentence, each in quotation marks."""
    return ", ".join(f'"{any_title(name)}"' for name in names)
