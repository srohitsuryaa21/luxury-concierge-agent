// Stands in for app/server.py: answers the interface's /api calls in the browser. Nothing leaves the page.
(() => {
  const real = window.fetch.bind(window), chats = new Map(), usage = {calls:0, failures:0, total_tokens:0};
  const ready = real('rules.json').then(r => r.json()).then(R => ({R, run:createAgent(R)}));
  const json = (d, status = 200) => new Response(JSON.stringify(d), {status, headers:{'Content-Type':'application/json'}});
  const now = () => new Date().toISOString();

  async function brief({brief, conversation_id}) {
    const {R, run} = await ready; let c = chats.get(conversation_id);
    if (!c) { const t = brief.split(/\s+/).join(' '); c = {id:crypto.randomUUID().replace(/-/g, ''), title:t.length > 72 ? t.slice(0, 71).trimEnd() + '…' : t, created_at:now(), messages:[]}; chats.set(c.id, c); }
    const r = run(brief, c.messages.filter(m => m.role === 'user').map(m => m.content));
    const doc = {conversation_id:c.id, summary:r.response, region:r.region, budget_eur:r.budget_eur, timeline_months:r.timeline_months, configuration:r.configuration, swatch:R.swatch[r.configuration.exterior_finish],
      price:r.price, availability:r.availability, complementary:r.complementary, knowledge:r.context, usage, provenance:{brief:'rules', configuration:'rules', proposals:r.revisions, rejected:[], removed_for_budget:r.removed_for_budget}};
    c.messages.push({role:'user', content:brief}, {role:'assistant', content:r.response, result:doc}); c.updated_at = now();
    const sse = (e, d) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`;
    return new Response(sse('document', doc) + sse('token', {t:r.response}) + sse('done', {usage, summary:r.response}));
  }
  window.fetch = async (url, o = {}) => {
    const p = String(url), id = p.split('/api/conversations/')[1], c = chats.get(id), body = o.body && JSON.parse(o.body);
    if (!p.startsWith('/api/')) return real(url, o);
    if (p === '/api/bootstrap') return json({samples:(await ready).R.samples, status:{ready:true, model:'Rules only, no AI model'}, usage});
    if (p === '/api/brief/stream') return brief(body);
    if (p === '/api/conversations') return json({conversations:[...chats.values()].sort((a, b) => a.updated_at < b.updated_at ? 1 : -1).map(c => { const a = c.messages.findLast(m => m.result).result; return {id:c.id, title:c.title, created_at:c.created_at, updated_at:c.updated_at, turns:c.messages.length / 2, last_model:a.configuration.model, last_region:a.region}; })});
    if (!c) return json({error:'No such conversation.'}, 404);
    if (o.method === 'DELETE') { chats.delete(id); return json({deleted:id}); }
    if (o.method === 'PATCH') { c.title = body.title; return json({id, title:c.title}); }
    return json(c);
  };
  addEventListener('DOMContentLoaded', () => {
    document.querySelector('.sidebar-foot').innerHTML = `<p style="margin:0;font-size:.78rem;line-height:1.5;opacity:.85">Live demo. Sample prices. This page runs the agent’s rules in your browser, and chats disappear on reload.</p>
      <p style="margin:.6rem 0 0;font-size:.78rem"><a style="color:inherit" href="https://github.com/srohitsuryaa21/luxury-concierge-agent">Code</a> · <a style="color:inherit" href="https://rohitsuryaa.com/work/luxury-concierge/">Case study</a></p>
      <div hidden>${['model','calls','fail','tokens','bar','note'].map(i => `<i id="m-${i}"></i>`).join('')}</div>`;
  });
})();
