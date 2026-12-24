"""Export the agent's own rules and catalogue for the browser demo, plus test cases.

Run from the repository root: uv run python demo/export.py
"""
import json
import os
import random
import sys
from pathlib import Path

for key in ("LLM_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ[key] = ""
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import lca.llm as llm
llm._OFFLINE = True
from app.server import FAMILY_SWATCH, SAMPLES
from lca.agent import LuxuryConciergeAgent, graph, reasoning
from lca.data import get_repository
from lca.rag import retriever
from lca.tools import catalog

repo = get_repository()
price = lambda rows: {r["name"]: r["price_eur"] for r in rows}
rules = {
    "models": {r["name"]: r["base_price_eur"] for r in repo.models()},
    "prices": {t: price(getattr(repo, t)()) for t in ("paints", "leathers", "veneers", "wheels", "options")},
    "swatch": {r["name"]: FAMILY_SWATCH.get(r["family"], "#4A4D52") for r in repo.paints()},
    "regions": {n: float(repo.region(n)["uplift_factor"]) for n in ("EU", "UK", "US", "GCC")},
    "availability": {f"{m}|{r}": repo.availability(m, r) for m in catalog.KNOWN_MODELS for r in ("EU", "UK", "US", "GCC")},
    "knowledge": [[r["title"], r["category"], f"{r['title']} {r['content']} {r['keywords']}"] for r in repo.knowledge()],
    "k": 4, "stopwords": sorted(retriever.STOPWORDS), "cues": graph._REGION_CUES, "defaults": reasoning.HOUSE_DEFAULTS,
    "tables": reasoning._MATERIAL_TABLES, "count": catalog.SIGNATURE_OPTION_COUNT,
    "select": {k: [getattr(catalog, f"_{n}_RULES"), getattr(catalog, f"_DEFAULT_{n}")] for k, n in
               (("model", "MODEL"), ("exterior_finish", "EXTERIOR"), ("interior_leather", "LEATHER"), ("veneer", "VENEER"), ("wheel", "WHEEL"))},
    "signature": [catalog._SIGNATURE_RULES, catalog._DEFAULT_SIGNATURES],
    "complementary": [catalog._COMPLEMENTARY_RULES, catalog._COMPLEMENTARY_BASE],
    "samples": [{"title": "Quiet and electric", "note": "Finds the model from the wording",
                 "brief": "I want a quiet electric luxury car for city use in London with sustainable materials."}] + SAMPLES[1:],
}
(ROOT / "demo" / "rules.json").write_text(json.dumps(rules, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

rng = random.Random(7)
words = sorted({w for group in (catalog._MODEL_RULES, catalog._EXTERIOR_RULES, catalog._LEATHER_RULES, catalog._VENEER_RULES, catalog._WHEEL_RULES,
                                catalog._SIGNATURE_RULES, catalog._COMPLEMENTARY_RULES) for ws, _ in group for w in ws})
places = ["London", "Dubai", "New York", "Riyadh", "Munich", "usage in Paris", "California"]
briefs = [c["input"] for c in json.loads((ROOT / "src/lca/evals/cases.json").read_text(encoding="utf-8"))] + [s["brief"] for s in rules["samples"]]
for _ in range(400):
    b = f"{rng.choice(places)} client, {', '.join(rng.sample(words, rng.randint(1, 5)))}"
    b += rng.choice(["", f" {rng.choice(catalog.KNOWN_MODELS)}"])
    b += rng.choice(["", f", budget {rng.randint(360, 760)}k", f", budget of €{rng.randint(360, 760)},000", ", 0.6m budget €0.6m"])
    briefs.append(b + rng.choice(["", f", {rng.randint(2, 14)} months", f", {rng.randint(2, 14)}-month timeline"]))
agent, cases = LuxuryConciergeAgent(), []
for i, b in enumerate(briefs):
    memory = [{"role": "user", "content": briefs[i - 1]}, {"role": "assistant", "content": "Noted."}] if i % 5 == 4 else []
    r = agent.invoke(b, memory=memory)
    cases.append({"brief": b, "history": [m["content"] for m in memory if m["role"] == "user"], "expect": {k: r[k] for k in
                  ("response", "configuration", "price", "availability", "region", "budget_eur", "timeline_months", "revisions", "removed_for_budget")}})
Path(sys.argv[1] if len(sys.argv) > 1 else "cases.out.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
print(len(cases), "cases")
