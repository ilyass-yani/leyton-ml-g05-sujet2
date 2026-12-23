"""Profil corrigé par le consultant : lecture du formulaire et contrôle avant la validation (US-04)."""

from __future__ import annotations

from datetime import date, datetime

from src.models import DateClaim, EvidenceClaim, ProjectProfile
from src.search.queries import MAX_LOCKS

DATE_FORMAT = "%d/%m/%Y"


def _clean(text: str) -> str:
    return " ".join(text.split())


def _claims(texts: list[str], proposed: list[EvidenceClaim]) -> list[EvidenceClaim]:
    """Un texte inchangé garde son passage d'origine ; un texte modifié n'est plus celui du document."""
    known = {_clean(claim.text): claim for claim in proposed}
    return [
        known.get(text) or EvidenceClaim(text=text, origin="consultant")
        for text in dict.fromkeys(filter(None, map(_clean, texts)))
    ]


def _start_date(text: str, proposed: DateClaim | None) -> DateClaim | None:
    try:
        value = datetime.strptime(text.strip(), DATE_FORMAT).date()
    except ValueError:
        return None
    # Une faute de frappe sur l'année fausserait le filtre d'antériorité (US-06).
    if not date(1950, 1, 1) <= value <= date.today():
        return None
    return proposed if proposed and proposed.value == value else DateClaim(value=value, origin="consultant")


def correct_profile(
    proposed: ProjectProfile,
    objectif: str,
    date_debut: str,
    verrous: list[str],
    mots_cles_fr: list[str],
    mots_cles_en: list[str],
) -> tuple[ProjectProfile, list[str]]:
    """Profil tel que le consultant l'a laissé, et ce qui empêche de le valider (liste vide : rien)."""
    profile = proposed.model_copy(
        update={
            "objective": next(iter(_claims([objectif], [proposed.objective] if proposed.objective else [])), None),
            "date_debut": _start_date(date_debut, proposed.date_debut),
            "verrous": _claims(verrous, proposed.verrous),
            "mots_cles_fr": _claims(mots_cles_fr, proposed.mots_cles_fr),
            "mots_cles_en": _claims(mots_cles_en, proposed.mots_cles_en),
        }
    )
    errors = []
    if profile.date_debut is None:
        errors.append("Date de début : indiquez une date réelle et passée, au format JJ/MM/AAAA.")
    if not 1 <= len(profile.verrous) <= MAX_LOCKS:
        errors.append(f"Verrous : gardez-en entre 1 et {MAX_LOCKS} (actuellement {len(profile.verrous)}).")
    if not profile.mots_cles_fr:
        errors.append("Mots-clés français : indiquez-en au moins un.")
    if not profile.mots_cles_en:
        errors.append("Mots-clés anglais : indiquez-en au moins un, la plupart des publications sont en anglais.")
    return profile, errors
