// The rules-only path of the agent, driven by rules.json (exported from the Python source).
(root => {
  const has = (text, words) => words.some(w => new RegExp(`(?<![\\p{L}\\p{N}_])${w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{N}_])`, 'u').test(text));
  const eur = n => n.toLocaleString('en-US');

  root.createAgent = R => {
    const tokens = t => (t.toLowerCase().match(/[a-z0-9]+/g) ?? []).filter(w => w.length > 1 && !R.stopwords.includes(w));
    const docs = R.knowledge.map(([source, category, text]) => { const t = tokens(text), n = {}; t.forEach(w => n[w] = (n[w] ?? 0) + 1); return {source, category, n, len:t.length || 1}; });
    const df = {}; docs.forEach(d => Object.keys(d.n).forEach(w => df[w] = (df[w] ?? 0) + 1));
    const retrieve = q => { const terms = tokens(q);
      return docs.map(d => ({d, s:terms.reduce((s, w) => s + (Object.hasOwn(d.n, w) ? d.n[w] / d.len * (Math.log((1 + docs.length) / (1 + df[w])) + 1) : 0), 0)}))
        .filter(x => x.s > 0).sort((a, b) => b.s - a.s).slice(0, R.k).map(x => ({source:x.d.source, category:x.d.category})); };
    const price = (t, name) => R.prices[t][name] ?? 0;
    const collect = (p, rules) => rules.flatMap(([w, o]) => has(p, w) ? o : []);
    const uniq = a => [...new Set(a)];

    function budgetOf(text) {
      for (const re of [/budget[^\d]{0,20}(\d[\d,]*\.?\d*)\s*(k|thousand|m|million)?/, /(?:eur|usd|gbp|[$€£])\s*(\d[\d,]*\.?\d*)\s*(k|thousand|m|million)?\s*budget/]) {
        const m = text.toLowerCase().match(re); if (!m) continue;
        const v = parseFloat(m[1].replace(/,/g, '')) * ({k:1e3, thousand:1e3, m:1e6, million:1e6}[m[2]] ?? 1);
        if (v > 0) return Math.trunc(v);
      }
      return null;
    }
    function monthsOf(text) { const t = text.toLowerCase().replace(/-/g, ' ').split(/\s+/); const i = t.findIndex((w, i) => /^\d+$/.test(w) && t[i + 1]?.startsWith('month')); return i < 0 ? null : +t[i]; }

    function quote(c, region) {
      const lines = [{item:c.model, category:'base', price_eur:R.models[c.model]}];
      R.tables.forEach(([key, t]) => lines.push({item:c[key], category:{paints:'paint', leathers:'leather', veneers:'veneer', wheels:'wheel'}[t], price_eur:price(t, c[key])}));
      c.signature_options.forEach(o => lines.push({item:o, category:'option', price_eur:price('options', o)}));
      const subtotal = lines.reduce((s, l) => s + l.price_eur, 0), f = R.regions[region];
      return {currency:'EUR', base_price:lines[0].price_eur, options_estimate:subtotal - lines[0].price_eur, line_items:lines, subtotal, regional_factor:f, estimated_total:Math.trunc(subtotal * f), confidence:'directional estimate for sales discovery, not a binding quote'};
    }
    function trim(c, limit) {
      const removed = [], sum = () => R.tables.reduce((s, [k, t]) => s + price(t, c[k]), 0) + c.signature_options.reduce((s, o) => s + price('options', o), 0);
      while (sum() > limit && c.signature_options.length) {
        const top = c.signature_options.reduce((a, b) => price('options', b) > price('options', a) ? b : a);
        c.signature_options = c.signature_options.filter(o => o !== top); removed.push(top);
      }
      for (const [k] of R.tables) { if (sum() <= limit) break; if (c[k] !== R.defaults[k]) { removed.push(c[k]); c[k] = R.defaults[k]; } }
      return removed;
    }

    return (brief, history = []) => {
      const profile = `${history.slice(-6).join(' ')} ${brief}`.trim(), low = profile.toLowerCase();
      const region = R.cues.find(([, cues]) => cues.some(c => has(low, [c])))?.[0] ?? 'EU';
      const named = ['Phantom','Ghost','Cullinan','Spectre'].find(m => has(low, [m.toLowerCase()])) ?? null;
      const budget = budgetOf(profile), months = monthsOf(profile), context = retrieve(profile);
      let config, cost, removed = [], proposals = 0;
      do {
        proposals++;
        const over = cost?.budget_fit === 'over_budget' ? Math.max(Math.trunc(budget / cost.regional_factor) - R.models[config.model], 0) : null;
        const choose = k => (R.select[k][0].find(([w]) => has(low, w)) ?? [0, R.select[k][1]])[1];
        config = {model:named ?? choose('model'), exterior_finish:choose('exterior_finish'), interior_leather:choose('interior_leather'), veneer:choose('veneer'), wheel:choose('wheel'),
          signature_options:uniq([...collect(low, R.signature[0]), ...R.signature[1]]).slice(0, R.count), rationale:`Selected for a ${region} client profile: ${profile}`};
        if (over !== null) { removed = trim(config, over); if (removed.length) config.rationale += ` Budget then required removing ${removed.join(', ')}, so the specification above supersedes any earlier mention of them.`; }
        cost = quote(config, region);
        if (budget) cost.budget_fit = cost.estimated_total <= budget ? 'fits' : 'over_budget';
      } while (cost.budget_fit === 'over_budget' && proposals < 2);

      const a = R.availability[`${config.model}|${region}`];
      const availability = {model:config.model, region, status:a.status, lead_time:`${a.lead_min_months}-${a.lead_max_months} months`, lead_min_months:a.lead_min_months, timeline_fit:months === null ? 'unknown' : months >= a.lead_min_months ? 'fits' : 'at risk'};
      const extra = uniq([...R.complementary[1], ...collect(low, R.complementary[0]), ...(config.model === 'Spectre' ? ['Regenerative drive briefing', 'Responsible material provenance pack'] : [])]);

      let money = '';
      if (budget) {
        money = cost.budget_fit === 'fits' ? `\nStated budget: EUR ${eur(budget)} - the estimate fits within budget.`
          : `\nStated budget: EUR ${eur(budget)} - the estimate is above the stated budget; flag this for a scope or trim-level discussion before proposing.`;
        if (cost.budget_fit !== 'fits' && Math.trunc(cost.base_price * cost.regional_factor) > budget) money += `\nNote: the ${config.model} base price alone is above this budget in ${region}, so no specification of this model will fit. A different model tier is the only route to the stated figure.`;
      }
      if (removed.length) money += `\nRemoved to meet the budget: ${removed.join(', ')}. Raise these with the client before proposing - they were part of the brief.`;
      const time = {'at risk':" The client's requested timeline is at risk against this lead time.", fits:" The client's requested timeline fits this lead time."}[availability.timeline_fit] ?? '';
      const response = `Recommended configuration: ${config.model} in ${config.exterior_finish} with ${config.interior_leather} and ${config.veneer}.\n\n`
        + `Why this fits: ${config.rationale} The selection balances the stated client usage, cabin mood, and regional availability.\n\n`
        + `Availability: ${availability.status} in ${region}, expected lead time ${availability.lead_time}.${time}\nEstimated investment: EUR ${eur(cost.estimated_total)} (${cost.confidence}).${money}\n\n`
        + `Complementary options: ${extra.join(', ')}.\n\nKnowledge used: ${context.map(c => c.source).join(', ') || 'No matching KB documents found.'}`;
      return {response, region, budget_eur:budget, timeline_months:months, configuration:config, price:cost, availability, complementary:extra, context, revisions:proposals, removed_for_budget:removed};
    };
  };
})(globalThis);
