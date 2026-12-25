"""Keyless Getty Vocabularies (ULAN & AAT) Open Linked Data client.

Queries the official public SPARQL endpoint at https://vocab.getty.edu/sparql.json
using only the Python standard library. Every returned entity preserves its
canonical ``source_url`` and ``retrieved_at`` timestamp under the ODC-By 1.0
license. When network access is disabled or the endpoint fails, callers receive
an empty list plus a named coverage gap — never invented authority data.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from artscope.config import Config, load_config
from artscope.evidence import utc_now
from artscope.sources.base import SourceStatus

SPARQL_URL = "https://vocab.getty.edu/sparql.json"
LICENSE = "ODC-By 1.0 (https://vocab.getty.edu/)"

_VOCAB_URI = {
    "ulan": "http://vocab.getty.edu/ulan/",
    "aat": "http://vocab.getty.edu/aat/",
}


def _escape_sparql_literal(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


def build_sparql_query(name: str, vocab: str = "ulan", limit: int = 5) -> str:
    """Build a conservative exact/prefix-free Lucene lookup against Getty LOD."""
    vocab_key = vocab.lower()
    if vocab_key not in _VOCAB_URI:
        raise ValueError(f"Unsupported Getty vocabulary: {vocab!r} (expected 'ulan' or 'aat')")
    safe_term = _escape_sparql_literal(name)
    safe_limit = max(1, min(int(limit), 25))
    scheme = _VOCAB_URI[vocab_key]
    return f"""
PREFIX gvp: <http://vocab.getty.edu/ontology#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX luc: <http://www.ontotext.com/owlim/lucene#>
PREFIX foaf: <http://xmlns.com/foaf/0.1/>
SELECT ?subject ?label ?scopeNote ?bio WHERE {{
  ?subject a gvp:Concept ;
           skos:inScheme <{scheme}> ;
           luc:term "{safe_term}" ;
           gvp:prefLabelGVP/xl:literalForm ?label .
  OPTIONAL {{ ?subject skos:scopeNote/rdf:value ?scopeNote . FILTER(lang(?scopeNote) = "en") }}
  OPTIONAL {{ ?subject foaf:focus/gvp:biographyPreferred/schema:description ?bio . }}
}} LIMIT {safe_limit}
""".strip()


def parse_sparql_bindings(
    payload: dict[str, Any],
    vocab: str = "ulan",
    retrieved_at: str | None = None,
) -> list[dict[str, Any]]:
    """Normalize Getty SPARQL JSON results into ArtScope authority records."""
    stamp = retrieved_at or utc_now()
    bindings = (payload.get("results") or {}).get("bindings") or []
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in bindings:
        if not isinstance(row, dict):
            continue
        subject = str((row.get("subject") or {}).get("value") or "").strip()
        if not subject or subject in seen:
            continue
        seen.add(subject)
        label = str((row.get("label") or {}).get("value") or "").strip()
        scope_note = str((row.get("scopeNote") or {}).get("value") or "").strip()
        biography = str((row.get("bio") or {}).get("value") or "").strip()
        identifier = subject.rstrip("/").rsplit("/", 1)[-1]
        records.append({
            "id": identifier,
            "vocabulary": vocab.upper(),
            "label": label or identifier,
            "biography": biography,
            "scope_note": scope_note,
            "source_url": subject,
            "retrieved_at": stamp,
            "license": LICENSE,
            "access_status": SourceStatus.PUBLIC_ACCESS.value,
        })
    return records


def lookup(
    name: str,
    vocab: str = "ulan",
    limit: int = 5,
    config: Config | None = None,
) -> dict[str, Any]:
    """Query Getty ULAN or AAT for ``name`` with graceful gap reporting."""
    cfg = config or load_config()
    term = (name or "").strip()
    vocab_key = (vocab or "ulan").lower()
    if vocab_key not in _VOCAB_URI:
        return {
            "query": term,
            "vocabulary": vocab_key.upper(),
            "records": [],
            "gaps": [f"getty: unsupported vocabulary {vocab!r}; expected 'ulan' or 'aat'"],
            "access_status": SourceStatus.BLOCKED.value,
            "license": LICENSE,
            "retrieved_at": utc_now(),
        }
    if not term:
        return {
            "query": term,
            "vocabulary": vocab_key.upper(),
            "records": [],
            "gaps": ["getty: empty lookup term"],
            "access_status": SourceStatus.PUBLIC_ACCESS.value,
            "license": LICENSE,
            "retrieved_at": utc_now(),
        }
    if not cfg.enable_network:
        return {
            "query": term,
            "vocabulary": vocab_key.upper(),
            "records": [],
            "gaps": ["getty: network disabled by configuration"],
            "access_status": SourceStatus.BLOCKED.value,
            "license": LICENSE,
            "retrieved_at": utc_now(),
        }

    sparql = build_sparql_query(term, vocab=vocab_key, limit=limit)
    url = f"{SPARQL_URL}?query={urllib.parse.quote(sparql, safe='')}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": cfg.user_agent,
            "Accept": "application/sparql-results+json",
        },
    )
    retrieved = utc_now()
    try:
        with urllib.request.urlopen(req, timeout=cfg.request_timeout) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                return {
                    "query": term,
                    "vocabulary": vocab_key.upper(),
                    "records": [],
                    "gaps": [f"getty: HTTP {status}"],
                    "access_status": SourceStatus.BLOCKED.value,
                    "license": LICENSE,
                    "retrieved_at": retrieved,
                }
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {
            "query": term,
            "vocabulary": vocab_key.upper(),
            "records": [],
            "gaps": [f"getty: request failed ({type(exc).__name__})"],
            "access_status": SourceStatus.BLOCKED.value,
            "license": LICENSE,
            "retrieved_at": retrieved,
        }

    records = parse_sparql_bindings(payload, vocab=vocab_key, retrieved_at=retrieved)
    gaps = [] if records else [f"getty: no {vocab_key.upper()} matches returned for {term!r}"]
    return {
        "query": term,
        "vocabulary": vocab_key.upper(),
        "records": records,
        "gaps": gaps,
        "access_status": SourceStatus.PUBLIC_ACCESS.value,
        "license": LICENSE,
        "retrieved_at": retrieved,
    }
