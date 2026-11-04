from lca.agent import LuxuryConciergeAgent, reasoning
from lca.data import get_repository


def test_agent_recommends_spectre_for_electric_client():
    agent = LuxuryConciergeAgent()
    result = agent.invoke("London client wants a quiet electric car with sustainable materials.")
    assert result["configuration"]["model"] == "Spectre"
    assert "Estimated investment" in result["response"]


def test_agent_uses_memory_for_region():
    agent = LuxuryConciergeAgent()
    memory = [{"role": "user", "content": "The client is based in Dubai."}]
    result = agent.invoke("They want a family car for mountain trips.", memory=memory)
    assert result["region"] == "GCC"
    assert result["configuration"]["model"] == "Cullinan"


def test_region_cues_match_on_word_boundaries():
    """"usage" contains "usa" - substring matching sent GCC clients to the US."""
    agent = LuxuryConciergeAgent()
    result = agent.invoke("Dubai client, mountain usage, 10-month timeline.")
    assert result["region"] == "GCC"


def test_assistant_turns_do_not_pollute_the_client_profile():
    agent = LuxuryConciergeAgent()
    memory = [
        {
            "role": "assistant",
            "content": "Describe the client, region, usage, cabin mood, timeline, and budget.",
        }
    ]
    result = agent.invoke("Dubai client wants a family car for mountain trips.", memory=memory)
    assert "Describe the client" not in result["client_profile"]
    assert result["region"] == "GCC"



def _proposal(**overrides):
    """A valid catalogue proposal, with fields swapped in to break it."""
    payload = {
        "model": "Ghost",
        "exterior_finish": "Commissioned Midnight Sapphire",
        "interior_leather": "Grace White full-grain leather",
        "veneer": "Piano Black technical veneer",
        "wheel": "22-inch part-polished forged wheel",
        "options": ["Starlight headliner"],
        "rationale": "Test fixture.",
    }
    payload.update(overrides)
    return payload


def test_invented_option_is_dropped_but_the_proposal_stands(monkeypatch):
    """Options are additive, so one bad entry does not invalidate the rest."""
    payload = _proposal(options=["Starlight headliner", "Anti-gravity suspension"])
    monkeypatch.setattr(reasoning, "complete_json", lambda *_: payload)

    proposal, source, rejected = reasoning.propose_configuration("brief", get_repository())

    assert source == "llm"
    assert proposal is not None
    assert proposal.options == ["Starlight headliner"]
    assert rejected == ["option: Anti-gravity suspension"]


def test_invented_core_material_discards_the_whole_proposal(monkeypatch):
    """A configuration is a coherent set: a missing finish invalidates it."""
    payload = _proposal(veneer="Unobtainium burl")
    monkeypatch.setattr(reasoning, "complete_json", lambda *_: payload)

    proposal, source, rejected = reasoning.propose_configuration("brief", get_repository())

    assert proposal is None
    assert source == "rules"
    assert "veneer: Unobtainium burl" in rejected
