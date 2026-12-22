"""Extract a traceable project profile without inventing evidence."""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date
from typing import NamedTuple

from src.models import DateClaim, EvidenceClaim, IngestedDocument, PassageRef, ProjectProfile


MAX_KEYWORDS = 8
# Titre de section -> rubrique du profil, dans l'ordre de priorité.
_SECTION_TITLES = (
    ("locks", re.compile(r"\bverrous?\b|\bincertitudes? (?:techni|scienti|technolog)")),
    ("hypotheses", re.compile(r"hypothèses?\b")),
    ("results", re.compile(r"(?:résultats?|essais?|observations?)\b")),
    ("objective", re.compile(r"objectifs?\b")),
    ("context", re.compile(r"contexte\b")),
)
# Rubriques qui disent de quoi parle le projet : les mots-clés en viennent.
_TOPIC_CATEGORIES = {"locks", "hypotheses", "objective", "context"}
_TITLE_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?|[ivx]+[.)]|[a-z][.)])\s+", re.IGNORECASE)
_LIST_MARK = re.compile(r"^(?:[-*•]|\d+[.)]|[a-z]\))\s+")
# « Verrou : … », « Verrou technique n° 2 – … », « Objectif : … »
_LABEL = re.compile(
    r"((?:contexte|objectif|verrou|incertitude|hypothèse|résultat|essai|observation)s?"
    r"(?: (?:techni|scienti|technolog)\w+)?)(?:\s*(?:n°\s*)?\d+)?(?:\s*:\s*|\s+[–—-]\s+)(.*)",
    re.IGNORECASE,
)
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

_MONTHS = (
    "janvier", "fevrier", "mars", "avril", "mai", "juin",
    "juillet", "aout", "septembre", "octobre", "novembre", "decembre",
)  # fmt: skip
# Rien d'autre n'est admis entre « début du projet » et la date : « début des essais : … » n'est pas le début du projet.
_START_DATE = re.compile(
    r"(?:date\s+de\s+(?:début|démarrage|lancement)(?:\s+(?:du|des)\s+(?:projet|travaux)|\s+de\s+l['’]opération)?"
    r"|(?:début|démarrage|lancement)\s+(?:(?:du|des)\s+(?:projet|travaux)|de\s+l['’]opération)"
    r"|(?:projet|travaux|opération)\s+(?:a|ont)\s+(?:été\s+)?(?:débuté|démarré|commencé|lancé)e?s?)"
    r"\s*[:|–—-]?\s*(?:le\s+)?"
    r"(?:(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})(?!\d)|(\d{1,2})(?:\s?er)?\s+([a-zéû]+)\s+(\d{4})(?!\d))",
    re.IGNORECASE,
)

_KEYWORDS_LABEL = re.compile(r"mots?[- ]cl(?:é|ef)s?\s*[:|–—-]\s*(.+)", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+(?:-[^\W_]+)*")
_PHRASE_BREAK = re.compile(r"[^\w\s'’-]+|\s[-–—]\s")
# Admis au milieu d'une expression (« degré de cure »), jamais au bord.
_LINK_WORDS = frozenset("à au aux d de des du en l la".split())
_STOPWORDS = _LINK_WORDS | frozenset(
    """a afin ainsi alors après aucun aucune aussi autre autres avant avec avoir ayant beaucoup car ce cela celle
    celles celui ces cet cette ceux chaque chez ci comme comment contre dans depuis derrière dès deux doit doivent donc
    dont elle elles encore enfin entre est et étaient était étant été être eux faible faire fait faut fois fort grâce
    hors il ils j je jusqu jusque le les leur leurs lors lorsqu lorsque m mais malgré même mêmes mieux moins n ne ni non
    nos notre nous on ont ou où par parfois pas pendant permet permettent peu peut peuvent plus plusieurs pour pourquoi
    près puis qu quand quatre que quel quelle quelles quels qui quoi reste restent s sa sans se selon sera seront ses
    seulement si soit son sont sous sur t tandis tel telle telles tels toujours tous tout toute toutes très trois trop
    un une vers via vos votre vous y""".split()
)
# Trop vagues pour être cherchés seuls ; gardés dans une expression (« essais de fatigue »).
_GENERIC_WORDS = frozenset(
    """améliorer améliore annexe approche calculer client comparer contexte date définir déterminer différent différents
    document données dossier entreprise équipe essai essais établir étude évaluer exemple figure hypothèse hypothèses
    important incertitude incertitudes méthode mesure mesurer mesures niveau nombre nouveau nouvelle nouvelles objectif
    objectifs obtenir page partie permettre principal problème projet question questions réaliser réduire réduit
    résultat résultats société solution supprimer système tableau tester travail travaux type utiliser valeur valeurs
    vérifier verrou verrous""".split()
)


class _Line(NamedTuple):
    document: IngestedDocument
    start: int
    text: str
    category: str | None
    is_title: bool

    def reference(self, position: int = 0) -> PassageRef:
        """Dernier passage qui contient cette position : c'est celui qui montre le plus de la suite."""
        passages = self.document.passages
        index = bisect_right(passages, self.start + position, key=lambda passage: passage.offset) - 1
        passage = passages[max(index, 0)]
        return PassageRef(
            passage_id=passage.passage_id,
            doc_id=passage.source_id,
            page=passage.page,
            section=passage.section,
            offset=passage.offset,
        )

    def claim(self, text: str) -> EvidenceClaim:
        return EvidenceClaim(text=text, evidence=[self.reference(max(self.text.find(text), 0))])


def _category(title: str) -> str | None:
    title = _TITLE_NUMBER.sub("", title.casefold())
    for category, pattern in _SECTION_TITLES:
        # Un verrou est nommé n'importe où dans le titre (« Identification des verrous »), le reste au début.
        if pattern.search(title) if category == "locks" else pattern.match(title):
            return category
    return None


def _read_lines(document: IngestedDocument) -> Iterator[_Line]:
    section: str | None = None
    category: str | None = None
    for match in re.finditer(r"[^\n]*\S[^\n]*", document.text):
        text = match[0].strip()
        line = _Line(document, match.start(), text, None, False)
        reference = line.reference()
        if reference.section != section:
            section = reference.section
            titles = reversed((section or "").split(" > "))
            category = next(filter(None, map(_category, titles)), None)
        is_title = bool(section) and match.start() == reference.offset and section.endswith(text)
        label = _LABEL.fullmatch(text)
        if label and not label[2]:
            # « Verrou : » seul sur sa ligne joue le rôle d'un titre pour les lignes suivantes.
            category = _category(label[1]) or category
            is_title = True
        yield line._replace(category=category, is_title=is_title)


def _find_start_date(lines: list[_Line]) -> DateClaim | None:
    """The project start date, or None when it is absent, incomplete, or differs between two passages."""
    evidence: dict[date, list[PassageRef]] = defaultdict(list)
    for line in lines:
        for match in _START_DATE.finditer(line.text):
            day, month, year, text_day, month_name, text_year = match.groups()
            if month_name:
                plain = unicodedata.normalize("NFD", month_name.casefold())
                plain = "".join(char for char in plain if not unicodedata.combining(char))
                if plain not in _MONTHS:
                    continue
                day, month, year = text_day, _MONTHS.index(plain) + 1, text_year
            try:
                found = date(int(year), int(month), int(day))
            except ValueError:
                continue
            reference = line.reference(match.start())
            if reference not in evidence[found]:
                evidence[found].append(reference)
    if len(evidence) != 1:
        return None
    ((value, references),) = evidence.items()
    return DateClaim(value=value, evidence=references)


def _phrases(text: str) -> Iterator[tuple[int, int, int]]:
    """Possible keywords of a line, as (start, end, number of meaningful words)."""
    start = 0
    for stop in [*(match.span() for match in _PHRASE_BREAK.finditer(text)), (len(text), len(text))]:
        words = list(_WORD.finditer(text, start, stop[0]))
        start = stop[1]
        for first in range(len(words)):
            meaningful = 0
            for last in range(first, min(first + 5, len(words))):
                word = words[last][0]
                if word.casefold() in _LINK_WORDS and last > first:
                    continue
                is_acronym = len(word) >= 2 and word.isupper()
                if word.casefold() in _STOPWORDS or word.isdigit() or not (is_acronym or len(word) >= 4):
                    break
                meaningful += 1
                span = [item[0] for item in words[first : last + 1]]
                if all(item.casefold() in _GENERIC_WORDS | _LINK_WORDS for item in span):
                    continue
                if meaningful > 1 or is_acronym or len(word) >= 5:
                    yield words[first].start(), words[last].end(), meaningful


def _find_keywords(lines: list[_Line]) -> list[EvidenceClaim]:
    """Keywords listed by the client, else the phrases the dossier repeats most about its own topic."""
    listed = [
        line.claim(keyword)
        for line in lines
        if (match := _KEYWORDS_LABEL.fullmatch(line.text))
        for keyword in (part.strip(" .") for part in re.split(r"[;,|]", match[1]))
        if keyword
    ]
    if listed:
        return _unique(listed)

    # Une phrase copiée d'un document à l'autre ne compte qu'une fois.
    body = list({line.text: line for line in reversed(lines) if not line.is_title}.values())[::-1]
    topic = [line for line in body if line.category in _TOPIC_CATEGORIES] or body
    counts = Counter(line.text[start:end].casefold() for line in body for start, end, _ in _phrases(line.text))
    candidates: dict[str, tuple[int, EvidenceClaim]] = {}
    for line in topic:
        for start, end, size in _phrases(line.text):
            phrase = line.text[start:end]
            key = phrase.casefold()
            if counts[key] > 1 and key not in candidates:
                # Une expression dit plus qu'un mot seul (« retards extrêmes », « retards »), mais se répète moins.
                weight = counts[key] * size**2
                candidates[key] = weight, EvidenceClaim(text=phrase, evidence=[line.reference(start)])
    chosen: dict[str, EvidenceClaim] = {}
    for key, (_, claim) in sorted(candidates.items(), key=lambda item: -item[1][0]):
        words = set(_WORD.findall(key))
        if not any(words <= set(_WORD.findall(other)) or words >= set(_WORD.findall(other)) for other in chosen):
            chosen[key] = claim
        if len(chosen) == MAX_KEYWORDS:
            break
    return list(chosen.values())


def _find_locks(lines: list[_Line]) -> list[EvidenceClaim]:
    """Locks of one document, from the most explicit form it uses: label, list, or paragraph."""
    named = [
        line.claim(label[2])
        for line in lines
        if (label := _LABEL.fullmatch(_TITLE_NUMBER.sub("", _LIST_MARK.sub("", line.text))))
        and label[2]
        and _category(label[1]) == "locks"
    ]
    section = [line for line in lines if line.category == "locks" and not line.is_title]
    items = [line.claim(line.text[mark.end() :]) for line in section if (mark := _LIST_MARK.match(line.text))]
    paragraphs = [line.claim(line.text) for line in section if not line.text.endswith(":")]
    return named or items or paragraphs


def _unique(claims: list[EvidenceClaim]) -> list[EvidenceClaim]:
    deduplicated: dict[str, EvidenceClaim] = {}
    for claim in claims:
        deduplicated.setdefault(claim.text.casefold(), claim)
    return list(deduplicated.values())


class RuleBasedProfileExtractor:
    """Create a deterministic, evidence-linked profile from titles, labels, lists and repeated phrases."""

    def extract(self, dossier_id: str, documents: list[IngestedDocument]) -> ProjectProfile:
        claims: dict[str, list[EvidenceClaim]] = defaultdict(list)
        lines: list[_Line] = []
        for document in documents:
            document_lines = list(_read_lines(document))
            lines.extend(document_lines)
            claims["locks"].extend(_find_locks(document_lines))
        if not claims["locks"]:
            # Aucun document ne présente ses verrous : on propose les phrases qui en parlent.
            claims["locks"] = [
                line.claim(line.text) for line in lines if not line.is_title and _category(line.text) == "locks"
            ]
        for line in lines:
            text = _LIST_MARK.sub("", line.text)
            lowered = text.casefold()
            if line.is_title or text.startswith("Scénario entièrement synthétique"):
                continue
            label = _LABEL.fullmatch(text)
            category = _category(label[1]) if label else line.category
            claim = line.claim(text)
            if category in ("objective", "context") and not text.endswith(":"):
                claims[category].append(line.claim(label[2]) if label else claim)
            if category == "hypotheses" and re.match(r"(h\d+|hypothèse)", lowered):
                claims["proposed"].append(claim)
                if any(marker in lowered for marker in ("testé", "mesuré", "comparé", "observé")):
                    claims["tested"].append(claim)
            # Moins de quatre mots : une cellule de tableau que le PDF a coupée, pas un résultat.
            if category == "results" and len(text.split()) >= 4 and not (
                text.startswith("|")
                or lowered.startswith(("ne pas remplir", "les valeurs doivent"))
                or "aucun résultat" in lowered
            ):
                claims["results"].append(claim)
            if any(marker in lowered for marker in _UNCERTAINTY_MARKERS):
                claims["uncertainties"].append(claim)

        return ProjectProfile(
            dossier_id=dossier_id,
            # Le contexte n'est proposé que si aucun objectif n'est écrit ; le consultant tranche.
            objective=next(iter(claims["objective"] or claims["context"]), None),
            date_debut=_find_start_date(lines),
            verrous=_unique(claims["locks"]),
            incertitudes=_unique(claims["uncertainties"]),
            hypotheses_testees=_unique(claims["tested"]),
            hypotheses_proposees=_unique(claims["proposed"]),
            resultats_essais=_unique(claims["results"]),
            mots_cles_fr=_find_keywords(lines),
            extraction_method="rules-v2",
        )
