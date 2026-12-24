"""Recherche bibliographique via des APIs publiques, sans dépendance externe."""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from typing import Callable, Mapping, Protocol


DEFAULT_TIMEOUT = 15.0
USER_AGENT = "leyton-ml-g05-sujet2/0.1 (student research prototype)"
Transport = Callable[[str, Mapping[str, str], float], bytes]
PostTransport = Callable[[str, Mapping[str, str], bytes, float], bytes]
_ARXIV_REQUEST_LOCK = threading.Lock()
_ARXIV_LAST_REQUEST = 0.0
_OPENALEX_REQUEST_LOCK = threading.Lock()
_OPENALEX_LAST_REQUEST = 0.0
_SEMANTIC_SCHOLAR_REQUEST_LOCK = threading.Lock()
_SEMANTIC_SCHOLAR_LAST_REQUEST = 0.0


class SearchError(RuntimeError):
    """Raised when a provider request or response cannot be used."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code

    @property
    def retryable(self) -> bool:
        return self.status_code == 429 or (
            self.status_code is not None and 500 <= self.status_code < 600
        )


@dataclass(frozen=True)
class SearchResult:
    """Provider-independent bibliographic record."""

    provider: str
    title: str | None
    abstract: str | None
    authors: tuple[str, ...]
    year: int | None
    identifier: str | None
    url: str | None
    published: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.provider, str) or not self.provider.strip():
            raise ValueError("provider must be a non-empty string")
        if self.title is not None and not isinstance(self.title, str):
            raise TypeError("title must be a string or None")
        if self.abstract is not None and not isinstance(self.abstract, str):
            raise TypeError("abstract must be a string or None")
        if not isinstance(self.authors, tuple) or not all(
            isinstance(author, str) for author in self.authors
        ):
            raise TypeError("authors must be a tuple of strings")
        if self.year is not None and (
            not isinstance(self.year, int) or isinstance(self.year, bool)
        ):
            raise TypeError("year must be an integer or None")
        if self.identifier is not None and not isinstance(self.identifier, str):
            raise TypeError("identifier must be a string or None")
        if self.url is not None and not isinstance(self.url, str):
            raise TypeError("url must be a string or None")
        if self.published is not None and not isinstance(self.published, str):
            raise TypeError("published must be a string or None")


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        ...


def _http_get(
    url: str, headers: Mapping[str, str], timeout: float = DEFAULT_TIMEOUT
) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, **headers},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise SearchError(
            f"HTTP {error.code} from {urllib.parse.urlsplit(url).netloc}",
            status_code=error.code,
        ) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise SearchError(
            f"Request to {urllib.parse.urlsplit(url).netloc} failed: {error.reason if isinstance(error, urllib.error.URLError) else error}"
        ) from error


def _http_post(
    url: str,
    headers: Mapping[str, str],
    data: bytes,
    timeout: float = DEFAULT_TIMEOUT,
) -> bytes:
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise SearchError(
            f"HTTP {error.code} from {urllib.parse.urlsplit(url).netloc}",
            status_code=error.code,
        ) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise SearchError(
            f"Request to {urllib.parse.urlsplit(url).netloc} failed: {error.reason if isinstance(error, urllib.error.URLError) else error}"
        ) from error


def _validate_search(query: str, limit: int) -> str:
    normalized = query.strip()
    if not normalized:
        raise ValueError("query must not be empty")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    return normalized


def _year(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str):
        match = re.search(r"\b(19|20|21)\d{2}\b", value)
        if match:
            return int(match.group(0))
    return None


def _publication_date(value: object) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if len(normalized) > 10 and normalized[10:11] in {"T", " "}:
        normalized = normalized[:10]
    match = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", normalized)
    if not match:
        return None
    year, month, day = match.groups()
    try:
        if month and day:
            date(int(year), int(month), int(day))
        elif month and not 1 <= int(month) <= 12:
            return None
    except ValueError:
        return None
    return "-".join(part for part in (year, month, day) if part)


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value or None


def _first_text(value: object) -> str | None:
    if isinstance(value, list):
        return next((text for item in value if (text := _text(item))), None)
    return _text(value)


def _string_values(value: object) -> tuple[str, ...]:
    values = value if isinstance(value, list) else [value]
    return tuple(text for item in values if (text := _text(item)))


class _Provider:
    name = ""

    def __init__(
        self, transport: Transport | None = None, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._transport = transport or _http_get
        self._timeout = timeout

    def _get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        return self._transport(url, headers or {}, self._timeout)

    def _json(self, url: str, headers: Mapping[str, str] | None = None) -> object:
        try:
            return json.loads(self._get(url, headers).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise SearchError(f"{self.name} returned invalid JSON") from error


class OpenAlexProvider(_Provider):
    name = "openalex"
    endpoint = "https://api.openalex.org/works"

    def __init__(
        self,
        transport: Transport | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        api_key: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(transport, timeout)
        self._api_key = api_key if api_key is not None else os.getenv("OPENALEX_API_KEY")
        self._sleep = sleep

    def _get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        global _OPENALEX_LAST_REQUEST
        interval = 0.1 if not self._api_key else 1 / 30
        with _OPENALEX_REQUEST_LOCK:
            wait = interval - (time.monotonic() - _OPENALEX_LAST_REQUEST)
            if wait > 0:
                self._sleep(wait)
            try:
                return super()._get(url, headers)
            finally:
                _OPENALEX_LAST_REQUEST = time.monotonic()

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query = _validate_search(query, limit)
        params: dict[str, str | int] = {"search": query, "per-page": limit}
        if self._api_key:
            params["api_key"] = self._api_key
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        payload = self._json(url)
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise SearchError("OpenAlex returned an unexpected response shape")
        records: list[SearchResult] = []
        for item in payload["results"]:
            if not isinstance(item, dict):
                raise SearchError("OpenAlex returned a malformed work record")
            authorships = item.get("authorships") or []
            authors = tuple(
                name
                for authorship in authorships
                if isinstance(authorship, dict)
                and isinstance((author := authorship.get("author")), dict)
                and (name := _text(author.get("display_name")))
            )
            doi = _text(item.get("doi"))
            records.append(
                SearchResult(
                    provider=self.name,
                    title=_text(item.get("title")),
                    abstract=_openalex_abstract(item.get("abstract_inverted_index")),
                    authors=authors,
                    year=_year(item.get("publication_year")),
                    identifier=doi or _text(item.get("id")),
                    url=doi or _text(item.get("id")),
                    published=_publication_date(item.get("publication_date")),
                )
            )
        return records


class CrossrefProvider(_Provider):
    name = "crossref"
    endpoint = "https://api.crossref.org/works"

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query = _validate_search(query, limit)
        url = f"{self.endpoint}?{urllib.parse.urlencode({'query': query, 'rows': limit})}"
        payload = self._json(url, {"Accept": "application/json"})
        if not isinstance(payload, dict):
            raise SearchError("Crossref returned an unexpected response shape")
        message = payload.get("message")
        items = message.get("items") if isinstance(message, dict) else None
        if items is None and isinstance(message, dict) and message.get("DOI"):
            items = [message]
        if not isinstance(items, list):
            raise SearchError("Crossref returned an unexpected response shape")
        return [_crossref_result(item) for item in items]

    def lookup_doi(self, doi: str) -> SearchResult | None:
        """Look up one exact DOI; a Crossref 404 is a normal not-found result."""
        if not isinstance(doi, str) or not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            raise ValueError("doi must be a valid DOI")
        encoded_doi = urllib.parse.quote(doi, safe="/")
        try:
            payload = self._json(
                f"{self.endpoint}/{encoded_doi}",
                {"Accept": "application/json"},
            )
        except SearchError as error:
            if error.status_code == 404:
                return None
            raise
        if not isinstance(payload, dict) or not isinstance(payload.get("message"), dict):
            raise SearchError("Crossref returned an unexpected DOI response shape")
        record = payload["message"]
        if not record.get("DOI"):
            raise SearchError("Crossref DOI response has no DOI")
        return _crossref_result(record)


def _crossref_result(item: object) -> SearchResult:
    if not isinstance(item, dict):
        raise SearchError("Crossref returned a malformed work record")
    titles = item.get("title") or []
    title = _text(titles[0]) if isinstance(titles, list) and titles else None
    author_items = item.get("author") or []
    authors = tuple(
        name
        for author in author_items
        if isinstance(author, dict)
        and (name := _text(" ".join(filter(None, (author.get("given"), author.get("family"))))))
    )
    doi = _text(item.get("DOI"))
    url_value = _text(item.get("URL"))
    return SearchResult(
        provider=CrossrefProvider.name,
        title=title,
        abstract=_text(item.get("abstract")),
        authors=authors,
        year=_crossref_year(item),
        identifier=doi,
        url=url_value or (f"https://doi.org/{doi}" if doi else None),
    )


class EpoOpsProvider(_Provider):
    name = "epo_ops"
    token_endpoint = "https://ops.epo.org/3.2/auth/accesstoken"
    endpoint = "https://ops.epo.org/3.2/rest-services/published-data/search/biblio,abstract"
    espacenet_endpoint = "https://worldwide.espacenet.com/patent/search"

    def __init__(
        self,
        transport: Transport | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        api_key: str | None = None,
        api_secret: str | None = None,
        token_transport: PostTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(transport, timeout)
        self._api_key = api_key if api_key is not None else os.getenv("EPO_OPS_KEY")
        self._api_secret = api_secret if api_secret is not None else os.getenv("EPO_OPS_SECRET")
        self._token_transport = token_transport or _http_post
        self._clock = clock
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._token_lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._api_secret)

    def _access_token(self) -> str:
        if not self.configured:
            raise SearchError("EPO_OPS_KEY and EPO_OPS_SECRET must be configured")
        with self._token_lock:
            if self._token and self._clock() < self._token_expires_at:
                return self._token
            credentials = base64.b64encode(
                f"{self._api_key}:{self._api_secret}".encode("utf-8")
            ).decode("ascii")
            headers = {
                "Authorization": f"Basic {credentials}",
                "Content-Type": "application/x-www-form-urlencoded",
            }
            try:
                payload = json.loads(
                    self._token_transport(
                        self.token_endpoint,
                        headers,
                        b"grant_type=client_credentials",
                        self._timeout,
                    ).decode("utf-8")
                )
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise SearchError("EPO OPS OAuth endpoint returned invalid JSON") from error
            if not isinstance(payload, dict):
                raise SearchError("EPO OPS OAuth endpoint returned an unexpected response")
            token = _text(payload.get("access_token"))
            expires_in = payload.get("expires_in")
            if isinstance(expires_in, str):
                try:
                    expires_in = float(expires_in)
                except ValueError:
                    expires_in = None
            if (
                not token
                or not isinstance(expires_in, (int, float))
                or isinstance(expires_in, bool)
                or expires_in <= 0
            ):
                raise SearchError("EPO OPS OAuth response has no valid access token")
            self._token = token
            self._token_expires_at = self._clock() + max(1.0, float(expires_in) - 30.0)
            return token

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query = _validate_search(query, limit)
        token = self._access_token()
        params = {"q": f"ti={query}"}
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        payload = self._get(
            url,
            {
                "Accept": "application/exchange+xml",
                "Authorization": f"Bearer {token}",
                "Range": f"1-{limit}",
            },
        )
        try:
            root = ET.fromstring(payload)
        except ET.ParseError as error:
            raise SearchError("EPO OPS returned invalid XML") from error
        records = []
        for document in root.iter():
            if _xml_local_name(document.tag) != "exchange-document":
                continue
            record = _epo_result(document)
            if record is None:
                raise SearchError(
                    "EPO OPS returned a patent without its number, title, publication date, or abstract"
                )
            records.append(record)
        return records


def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml_text(element: ET.Element, name: str) -> str | None:
    for child in element.iter():
        if _xml_local_name(child.tag) == name:
            return _text(" ".join("".join(child.itertext()).split()))
    return None


def _epo_publication_date(value: str | None) -> str | None:
    if value is None:
        return None
    compact = value.strip()
    if compact.isdigit() and len(compact) in {4, 6, 8}:
        compact = f"{compact[:4]}-{compact[4:6]}-{compact[6:]}" if len(compact) == 8 else (
            f"{compact[:4]}-{compact[4:]}" if len(compact) == 6 else compact
        )
    return _publication_date(compact)


def _epo_result(document: ET.Element) -> SearchResult | None:
    titles = [
        child
        for child in document.iter()
        if _xml_local_name(child.tag) == "invention-title"
    ]
    title_element = next(
        (
            item
            for item in titles
            if item.attrib.get("lang") == "en"
            or item.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") == "en"
        ),
        titles[0] if titles else None,
    )
    title = _text(" ".join("".join(title_element.itertext()).split())) if title_element is not None else None
    abstract_element = next(
        (child for child in document.iter() if _xml_local_name(child.tag) == "abstract"),
        None,
    )
    abstract = (
        _text(" ".join("".join(abstract_element.itertext()).split()))
        if abstract_element is not None
        else None
    )
    publication_reference = next(
        (child for child in document.iter() if _xml_local_name(child.tag) == "publication-reference"),
        None,
    )
    document_id = None
    if publication_reference is not None:
        document_ids = [
            child
            for child in publication_reference.iter()
            if _xml_local_name(child.tag) == "document-id"
        ]
        document_id = next(
            (item for item in document_ids if item.attrib.get("document-id-type") == "docdb"),
            document_ids[0] if document_ids else None,
        )
    country = _xml_text(document_id, "country") if document_id is not None else None
    number = _xml_text(document_id, "doc-number") if document_id is not None else None
    kind = _xml_text(document_id, "kind") if document_id is not None else None
    published = _epo_publication_date(
        _xml_text(document_id, "date") if document_id is not None else None
    )
    attributes = document.attrib
    country = country or attributes.get("country")
    number = number or attributes.get("doc-number")
    kind = kind or attributes.get("kind")
    if not published:
        published = _epo_publication_date(attributes.get("date"))
    if not country or not number:
        return None
    publication_number = number if number.upper().startswith(country.upper()) else country + number
    patent_number = f"{publication_number}{kind or ''}"
    if not title or not abstract or not published:
        return None
    return SearchResult(
        provider=EpoOpsProvider.name,
        title=title,
        abstract=abstract,
        authors=(),
        year=int(published[:4]),
        identifier=patent_number,
        url=f"{EpoOpsProvider.espacenet_endpoint}?{urllib.parse.urlencode({'q': f'pn={patent_number}'})}",
        published=published,
    )


class SemanticScholarProvider(_Provider):
    name = "semantic_scholar"
    endpoint = "https://api.semanticscholar.org/graph/v1/paper/search"

    def __init__(
        self,
        transport: Transport | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        api_key: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(transport, timeout)
        self._api_key = (
            api_key
            if api_key is not None
            else os.getenv("SEMANTIC_SCHOLAR_API_KEY")
        )
        self._sleep = sleep

    def _get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        global _SEMANTIC_SCHOLAR_LAST_REQUEST
        with _SEMANTIC_SCHOLAR_REQUEST_LOCK:
            wait = 1.0 - (time.monotonic() - _SEMANTIC_SCHOLAR_LAST_REQUEST)
            if wait > 0:
                self._sleep(wait)
            try:
                return super()._get(url, headers)
            finally:
                _SEMANTIC_SCHOLAR_LAST_REQUEST = time.monotonic()

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query = _validate_search(query, limit)
        params = {
            "query": query,
            "limit": str(limit),
            "fields": "title,abstract,authors,year,publicationDate,externalIds,url",
        }
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        headers = {"x-api-key": self._api_key} if self._api_key else {}
        payload = self._json(url, headers)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise SearchError("Semantic Scholar returned an unexpected response shape")
        records: list[SearchResult] = []
        for item in payload["data"]:
            if not isinstance(item, dict):
                raise SearchError("Semantic Scholar returned a malformed paper record")
            authors = tuple(
                name
                for author in (item.get("authors") or [])
                if isinstance(author, dict)
                and (name := _text(author.get("name")))
            )
            external_ids = item.get("externalIds")
            external_ids = external_ids if isinstance(external_ids, dict) else {}
            identifier = _text(external_ids.get("DOI")) or _text(
                external_ids.get("ArXiv")
            )
            records.append(
                SearchResult(
                    provider=self.name,
                    title=_text(item.get("title")),
                    abstract=_text(item.get("abstract")),
                    authors=authors,
                    year=_year(item.get("year")),
                    identifier=identifier,
                    url=_text(item.get("url")),
                    published=_publication_date(item.get("publicationDate"))
                    or (str(item["year"]) if _year(item.get("year")) else None),
                )
            )
        return records


class HalProvider(_Provider):
    name = "hal"
    endpoint = "https://api.hal.science/search/"

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query = _validate_search(query, limit)
        escaped = re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", query)
        solr_query = f'title_t:"{escaped}" OR abstract_t:"{escaped}"'
        params = {
            "q": solr_query,
            "wt": "json",
            "fl": "docid,title_s,authFullName_s,producedDateY_i,producedDate_tdate,doiId_s,uri_s,abstract_s",
            "rows": str(limit),
        }
        payload = self._json(f"{self.endpoint}?{urllib.parse.urlencode(params)}")
        response = payload.get("response") if isinstance(payload, dict) else None
        docs = response.get("docs") if isinstance(response, dict) else None
        if not isinstance(docs, list):
            raise SearchError("HAL returned an unexpected response shape")
        results = []
        for item in docs:
            if not isinstance(item, dict):
                raise SearchError("HAL returned a malformed document record")
            title = _first_text(item.get("title_s"))
            authors = _string_values(item.get("authFullName_s"))
            doi = _text(item.get("doiId_s"))
            record_id = _text(item.get("docid"))
            published = _publication_date(item.get("producedDate_tdate"))
            if not published:
                published = _publication_date(item.get("producedDateY_i"))
            results.append(
                SearchResult(
                    provider=self.name,
                    title=title,
                    abstract=_first_text(item.get("abstract_s")),
                    authors=authors,
                    year=_year(published),
                    identifier=doi or record_id,
                    url=_text(item.get("uri_s")),
                    published=published,
                )
            )
        return results


class ArxivProvider(_Provider):
    name = "arxiv"
    endpoint = "https://export.arxiv.org/api/query"
    atom_ns = {"atom": "http://www.w3.org/2005/Atom"}

    def _get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        global _ARXIV_LAST_REQUEST
        with _ARXIV_REQUEST_LOCK:
            wait = 3.0 - (time.monotonic() - _ARXIV_LAST_REQUEST)
            if wait > 0:
                time.sleep(wait)
            try:
                return super()._get(url, headers)
            finally:
                _ARXIV_LAST_REQUEST = time.monotonic()

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        query = _validate_search(query, limit)
        params = {"search_query": f"all:{query}", "max_results": str(limit)}
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        try:
            root = ET.fromstring(self._get(url))
        except ET.ParseError as error:
            raise SearchError("arXiv returned invalid Atom XML") from error
        records: list[SearchResult] = []
        for entry in root.findall("atom:entry", self.atom_ns):
            title = _text(_xml_value(entry, "title", self.atom_ns))
            abstract = _text(_xml_value(entry, "summary", self.atom_ns))
            entry_url = _text(_xml_value(entry, "id", self.atom_ns))
            authors = tuple(
                name
                for author in entry.findall("atom:author", self.atom_ns)
                if (name := _text(_xml_value(author, "name", self.atom_ns)))
            )
            published = _xml_value(entry, "published", self.atom_ns)
            identifier = _arxiv_identifier(entry_url)
            records.append(
                SearchResult(
                    provider=self.name,
                    title=title,
                    abstract=abstract,
                    authors=authors,
                    year=_year(published),
                    identifier=identifier,
                    url=entry_url,
                    published=_publication_date(published),
                )
            )
        return records


def _xml_value(element: ET.Element, tag: str, namespaces: Mapping[str, str]) -> str | None:
    child = element.find(f"atom:{tag}", namespaces)
    return child.text if child is not None else None


def _arxiv_identifier(url: str | None) -> str | None:
    if not url:
        return None
    match = re.search(r"arxiv\.org/abs/([^?#]+)", url)
    return match.group(1) if match else url


def _crossref_year(item: Mapping[str, object]) -> int | None:
    for field in ("published-print", "published-online", "published", "created"):
        date = item.get(field)
        if isinstance(date, dict):
            parts = date.get("date-parts")
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                return _year(parts[0][0])
    return None


def _openalex_abstract(value: object) -> str | None:
    if not isinstance(value, dict):
        return None
    positions: dict[int, list[str]] = {}
    for token, indexes in value.items():
        if isinstance(token, str) and isinstance(indexes, list):
            for index in indexes:
                if isinstance(index, int):
                    positions.setdefault(index, []).append(token)
    if not positions:
        return None
    return " ".join(
        " ".join(positions[index]) for index in sorted(positions)
    )
