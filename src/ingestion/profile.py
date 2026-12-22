"""Extract a traceable project profile without inventing evidence."""

from __future__ import annotations

import re

from src.models import EvidenceClaim, IngestedDocument, PassageRef, ProjectProfile


_SECTION_LABELS = {
    "objective": ("contexte", "objectif"),
    "locks": ("verrou", "incertitude technique"),
    "hypotheses": ("hypothèse",),
    "results": ("résultat", "essai", "observation"),
}
_INLINE_SECTION_LABELS = {
    "objective": ("contexte:", "objectif:"),
    "locks": ("verrou:", "incertitude technique:"),
    "hypotheses": ("hypothèse:", "hypothèses:"),
    "results": ("résultat:", "résultats:", "essai:", "essais:", "observation:"),
}
_KEYWORD_TRANSLATIONS = {
    "inspection": ("inspection", "inspection"),
    "vision": ("vision industrielle", "industrial vision"),
    "détection": ("détection de défauts", "defect detection"),
    "défaut": ("défaut de surface", "surface defect"),
    "éclairage": ("variation d'éclairage", "illumination variation"),
    "reflet": ("reflet spéculaire", "specular reflection"),
    "fissure": ("microfissure", "microcrack"),
    "composite": ("matériau composite", "composite material"),
    "cure": ("degré de cure", "degree of cure"),
    "thermique": ("gradient thermique", "thermal gradient"),
    "capteur": ("fusion de capteurs", "sensor fusion"),
    "planification": ("planification robuste", "robust scheduling"),
    "atelier": ("ordonnancement d'atelier", "job shop scheduling"),
    "panne": ("panne machine", "machine breakdown"),
    "retard": ("retards extrêmes", "extreme tardiness"),
    "perturbation": ("replanification robuste", "robust rescheduling"),
}
_UNCERTAINTY_MARKERS = (
    "incertain",
    "reste à",
    "à établir",
    "à mesurer",
    "à caractériser",
    "question ouverte",
    "aucun résultat",
    "non disponible",
    "inconnu",
    "?",
)


def _clean_line(line: str) -> str:
    return re.sub(r"^#+\s*|^>\s*|^[-*]\s*|^\d+[.)]\s*", "", line).strip()


def _reference_for_line(document: IngestedDocument, line_start: int) -> PassageRef:
    passage = next(
        (
            candidate
            for candidate in document.passages
            if candidate.offset <= line_start < candidate.offset + len(candidate.text)
        ),
        document.passages[0],
    )
    return PassageRef(
        passage_id=passage.passage_id,
        doc_id=passage.source_id,
        page=passage.page,
        offset=passage.offset,
    )


class RuleBasedProfileExtractor:
    """Create a deterministic, evidence-linked profile from headings and bullets."""

    def extract(
        self, dossier_id: str, documents: list[IngestedDocument]
    ) -> ProjectProfile:
        categorized: dict[str, list[EvidenceClaim]] = {
            "objective": [],
            "locks": [],
            "hypotheses": [],
            "proposed_hypotheses": [],
            "tested_hypotheses": [],
            "results": [],
            "uncertainties": [],
        }
        all_lines: list[tuple[str, PassageRef]] = []
        for document in documents:
            section = ""
            cursor = 0
            for raw_line in document.text.splitlines():
                start = document.text.find(raw_line, cursor)
                if start < 0:
                    start = cursor
                cursor = start + len(raw_line) + 1
                line = _clean_line(raw_line)
                if not line or line.startswith("Scénario entièrement synthétique"):
                    continue
                reference = _reference_for_line(document, start)
                all_lines.append((line, reference))

                lowered = line.casefold()
                if raw_line.lstrip().startswith("#"):
                    heading = lowered.strip("# ").strip()
                    heading_order = ("locks", "hypotheses", "results", "objective")
                    section = next(
                        (
                            category
                            for category in heading_order
                            if heading.startswith(_SECTION_LABELS[category])
                        ),
                        heading,
                    )
                    continue
                inline_section = next(
                    (
                        category
                        for category, prefixes in _INLINE_SECTION_LABELS.items()
                        if lowered.startswith(prefixes)
                    ),
                    None,
                )
                if inline_section is not None:
                    section = inline_section
                    continue

                claim = EvidenceClaim(text=line, evidence=[reference])
                if section == "objective" and not categorized["objective"]:
                    categorized["objective"].append(claim)
                if section == "locks" and (
                    raw_line.lstrip().startswith(("-", "*"))
                    or re.match(r"^\s*\d+[.)]", raw_line)
                    or re.match(r"^(verrou|incertitude)\b\s*[:—-]", lowered)
                ):
                    categorized["locks"].append(claim)
                if section == "hypotheses" and re.match(
                    r"^(h\d+|hypothèse)", lowered
                ):
                    categorized["proposed_hypotheses"].append(claim)
                    if any(
                        marker in lowered
                        for marker in ("testé", "mesuré", "comparé", "observé")
                    ):
                        categorized["tested_hypotheses"].append(claim)
                if section == "results" and not (
                    raw_line.lstrip().startswith("|")
                    or lowered.startswith(("ne pas remplir", "les valeurs doivent"))
                    or "aucun résultat" in lowered
                ):
                    categorized["results"].append(claim)
                if any(marker in lowered for marker in _UNCERTAINTY_MARKERS):
                    categorized["uncertainties"].append(claim)

        if not categorized["locks"]:
            categorized["locks"] = [
                claim
                for line, reference in all_lines
                if any(marker in line.casefold() for marker in ("verrou", "incertitude"))
                for claim in [EvidenceClaim(text=line, evidence=[reference])]
            ]
        keywords_fr: list[EvidenceClaim] = []
        keywords_en: list[EvidenceClaim] = []
        keyword_reference = (
            categorized["locks"][0].evidence[0]
            if categorized["locks"]
            else (all_lines[0][1] if all_lines else None)
        )
        if keyword_reference:
            corpus = " ".join(line.casefold() for line, _ in all_lines)
            for term, translations in _KEYWORD_TRANSLATIONS.items():
                if term in corpus and len(keywords_fr) < 8:
                    keywords_fr.append(
                        EvidenceClaim(text=translations[0], evidence=[keyword_reference])
                    )
                    keywords_en.append(
                        EvidenceClaim(text=translations[1], evidence=[keyword_reference])
                    )

        def unique(claims: list[EvidenceClaim]) -> list[EvidenceClaim]:
            deduplicated: dict[str, EvidenceClaim] = {}
            for claim in claims:
                deduplicated.setdefault(claim.text.casefold(), claim)
            return list(deduplicated.values())

        return ProjectProfile(
            dossier_id=dossier_id,
            objective=categorized["objective"][0] if categorized["objective"] else None,
            etat_initial_technique=None,
            verrous=unique(categorized["locks"]),
            incertitudes=unique(categorized["uncertainties"]),
            hypotheses_testees=unique(categorized["tested_hypotheses"]),
            hypotheses_proposees=unique(categorized["proposed_hypotheses"]),
            resultats_essais=unique(categorized["results"]),
            mots_cles_fr=keywords_fr,
            mots_cles_en=keywords_en,
            extraction_method="rules-v1",
        )
