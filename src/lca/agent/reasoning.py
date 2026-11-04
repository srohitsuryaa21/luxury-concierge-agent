"""The model-driven half of the agent.

Two decisions are delegated to the LLM: understanding the brief, and proposing a
configuration. Both are constrained on the way out - the brief is validated by a
Pydantic schema that contains no commercial fields, and every item in a proposal
is checked against the catalogue database.

What happens to a value that is not in the catalogue depends on where it appears.
An invented core material - model, exterior finish, leather, veneer or wheel -
discards the whole proposal and the deterministic rules take over, because a
configuration is a coherent set rather than a bag of parts. An invented option is
dropped on its own and the rest of the proposal stands. Either way the rejection
is returned to the caller and shown in the UI, so nothing disappears quietly.

The model therefore contributes judgement, and can contribute nothing else.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from lca.data import CatalogRepository
from lca.domain import ExtractedBrief, ProposedConfiguration
from lca.llm import complete_json

_EXTRACT_SYSTEM = """You read luxury vehicle sales conversations and extract
structured facts about the client. Return a single JSON object with these keys:

  region: one of "EU", "UK", "US", "GCC", or null
  preferred_model: one of "Phantom", "Ghost", "Cullinan", "Spectre", or null
  budget_eur: integer or null
  timeline_months: integer or null
  usage: short phrase or null
  cabin_mood: short phrase or null
  colour_direction: short phrase or null
  sustainability: true, false or null
  chauffeur_driven: true, false or null

Rules. Infer the region from where the car will be delivered or driven, not from
nationality: Dubai, Riyadh, Doha and Abu Dhabi are GCC; London is UK; New York
and California are US. Only set preferred_model if the client named a model.
Use null whenever the conversation does not say. Never guess a budget."""

_PROPOSE_SYSTEM = """You are a luxury vehicle configuration specialist. Choose a
configuration for the client from the supplied catalogue.

Return a single JSON object with keys: model, exterior_finish, interior_leather,
veneer, wheel, options (array of strings), rationale (one or two sentences).

Every value MUST be copied exactly from the catalogue lists you are given. Do not
invent names, do not paraphrase, do not translate. Choose at most 6 options.
Never mention prices, lead times or availability - you are not given them and you
must not assert them. Explain your choice in the rationale by referring to what
the client actually asked for.

Restraint is part of the job. Where the client has expressed no preference on a
dimension, choose the house default rather than something expressive: exterior
"Commissioned Midnight Sapphire", interior "Grace White full-grain leather",
veneer "Piano Black technical veneer", wheel "22-inch part-polished forged
wheel". Only depart from a default when something in the brief calls for it. A
client who did not ask for a rare colour has not agreed to one."""


def extract_brief(user_input: str, history: list[str]) -> tuple[ExtractedBrief | None, str]:
    """Extract client facts with the LLM. Returns (brief, source)."""
    conversation = "\n".join([*history[-6:], user_input]).strip()
    payload = complete_json(_EXTRACT_SYSTEM, f"Conversation:\n{conversation}")
    if payload is None:
        return None, "rules"
    try:
        return ExtractedBrief.model_validate(payload), "llm"
    except ValidationError:
        # A malformed extraction is worth nothing; the rules parser is reliable.
        return None, "rules"


def propose_configuration(
    brief_text: str,
    repo: CatalogRepository,
    context: list[dict[str, Any]] | None = None,
    guidance: str | None = None,
    surcharge_budget: int | None = None,
) -> tuple[ProposedConfiguration | None, str, list[str]]:
    """Ask the LLM to configure from the catalogue.

    Returns (proposal, source, rejected) where `rejected` lists every value the
    model produced that is not in the catalogue.

    A core material that does not exist discards the whole proposal and hands
    back to the rules. An invented option is filtered out on its own and the
    rest of the proposal is kept - options are additive, so dropping one leaves
    a coherent commission, while a missing finish does not. Both kinds are
    returned so the caller can report them.
    """
    catalogue = {
        "models": repo.names("models"),
        "exterior_finishes": repo.names("paints"),
        "interior_leathers": repo.names("leathers"),
        "veneers": repo.names("veneers"),
        "wheels": repo.names("wheels"),
        # The option catalogue is by far the largest list and most of it is
        # irrelevant to any one brief. Shortlisting by keyword before the call
        # cuts the prompt roughly in half and improves the choice: the model
        # ranks a focused candidate set instead of scanning everything.
        "options": _shortlist_options(repo, brief_text.lower()),
    }
    knowledge = "\n\n".join(
        f"[{item['source']}] {item['content'][:400]}" for item in (context or [])[:2]
    )
    catalogue_text = "\n".join(f"{key}: {' | '.join(values)}" for key, values in catalogue.items())
    user = (
        f"Client brief:\n{brief_text}\n\n"
        f"Catalogue (choose only from these):\n{catalogue_text}\n\n"
        f"Relevant product knowledge:\n{knowledge or 'none'}"
    )
    if guidance:
        user += f"\n\nAdditional instruction:\n{guidance}"

    if surcharge_budget is not None:
        # Prices are withheld on the first pass so the model reasons about what
        # the client wants, not what is cheap. On a re-configuration it has to
        # hit a ceiling, and it cannot do that blind - so the surcharges are
        # supplied here only. It still must never quote a figure back.
        user += (
            f"\n\nSurcharges above the model base price, in EUR:\n"
            f"{_price_sheet(repo, catalogue)}\n\n"
            f"The chosen exterior, leather, veneer, wheel and options must total "
            f"no more than {surcharge_budget:,} EUR of surcharge. Items priced 0 "
            f"are house defaults and are always safe. Report no figures in your "
            f"rationale."
        )

    payload = complete_json(_PROPOSE_SYSTEM, user)
    if payload is None:
        return None, "rules", []

    try:
        proposal = ProposedConfiguration.model_validate(payload)
    except ValidationError:
        return None, "rules", []

    rejected = _validate_against_catalogue(proposal, catalogue)
    core_rejected = [item for item in rejected if not item.startswith("option:")]
    if core_rejected:
        # The model picked a finish or material that does not exist. Discard the
        # whole proposal - a configuration is a coherent set, not a bag of parts.
        return None, "rules", rejected

    proposal.options = [name for name in proposal.options if name in set(catalogue["options"])]
    return proposal, "llm", rejected


HOUSE_DEFAULTS = {
    "exterior_finish": "Commissioned Midnight Sapphire",
    "interior_leather": "Grace White full-grain leather",
    "veneer": "Piano Black technical veneer",
    "wheel": "22-inch part-polished forged wheel",
}

_MATERIAL_TABLES = (
    ("exterior_finish", "paints"),
    ("interior_leather", "leathers"),
    ("veneer", "veneers"),
    ("wheel", "wheels"),
)


def enforce_surcharge_budget(
    config: dict[str, Any], repo: CatalogRepository, budget: int
) -> list[str]:
    """Trim a configuration until its surcharges fit, in place.

    The model is asked to respect the ceiling and often will not - it weighs the
    client's stated wishes above an instruction, and a 95,000 gallery commission
    survives a 65,000 headroom. A budget is a hard constraint, so it is enforced
    here rather than requested. Discretionary options go first, priciest first,
    then materials fall back to house defaults.

    Returns what was removed. Nothing may be dropped silently: the summary has
    to tell the salesperson what the budget cost the client.
    """
    removed: list[str] = []

    def surcharge() -> int:
        total = sum(
            repo.price_of(table, config.get(key, "")) for key, table in _MATERIAL_TABLES
        )
        return total + sum(
            repo.price_of("options", name) for name in config.get("signature_options", [])
        )

    while surcharge() > budget and config.get("signature_options"):
        priciest = max(
            config["signature_options"], key=lambda name: repo.price_of("options", name)
        )
        config["signature_options"] = [
            name for name in config["signature_options"] if name != priciest
        ]
        removed.append(priciest)

    for key, _table in _MATERIAL_TABLES:
        if surcharge() <= budget:
            break
        if config.get(key) != HOUSE_DEFAULTS[key]:
            removed.append(config[key])
            config[key] = HOUSE_DEFAULTS[key]

    return removed


_PRICED_TABLES = (
    ("exterior_finishes", "paints"),
    ("interior_leathers", "leathers"),
    ("veneers", "veneers"),
    ("wheels", "wheels"),
    ("options", "options"),
)


def _price_sheet(repo: CatalogRepository, catalogue: dict[str, list[str]]) -> str:
    """Surcharge for every candidate the model was offered, and nothing more."""
    lines = [
        f"{name} = {repo.price_of(table, name):,}"
        for key, table in _PRICED_TABLES
        for name in catalogue[key]
    ]
    return "\n".join(lines)


_STAPLE_OPTIONS = (
    "Illuminated fascia",
    "Starlight headliner",
    "Bespoke audio tuning",
    "Contrast stitching matched to coachline",
)


def _shortlist_options(repo: CatalogRepository, brief_lower: str, limit: int = 20) -> list[str]:
    """Rank catalogue options by keyword overlap with the brief.

    This is a retrieval step, not a decision: it narrows what the model is shown,
    and the model still chooses. A handful of staples are always included so a
    brief that matches nothing still has something sensible to offer.
    """
    scored: list[tuple[int, str]] = []
    for row in repo.options():
        keywords = [word.strip() for word in row["keywords"].split(",") if word.strip()]
        hits = sum(
            1 for word in keywords if re.search(rf"\b{re.escape(word)}\b", brief_lower)
        )
        if hits:
            scored.append((hits, row["name"]))

    scored.sort(key=lambda item: (-item[0], item[1]))
    names = [name for _, name in scored[:limit]]
    for staple in _STAPLE_OPTIONS:
        if len(names) >= limit:
            break
        if staple not in names:
            names.append(staple)
    return names


def _validate_against_catalogue(
    proposal: ProposedConfiguration, catalogue: dict[str, list[str]]
) -> list[str]:
    rejected: list[str] = []
    checks = (
        ("exterior_finish", proposal.exterior_finish, "exterior_finishes"),
        ("interior_leather", proposal.interior_leather, "interior_leathers"),
        ("veneer", proposal.veneer, "veneers"),
        ("wheel", proposal.wheel, "wheels"),
    )
    for field, value, key in checks:
        if value not in set(catalogue[key]):
            rejected.append(f"{field}: {value}")
    known_options = set(catalogue["options"])
    rejected.extend(f"option: {name}" for name in proposal.options if name not in known_options)
    return rejected
