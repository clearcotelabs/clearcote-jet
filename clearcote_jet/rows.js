// {title: the heading above it, rows} for every group of three or more alike siblings outside the page's navigation, whole: also rows scrolled out of view,
// which the decision model does not see. For each row its name and the rest of its text without struck-through old
// prices. rank.py keeps the group whose rows can be sorted. Only reads. Must never throw.
(() => {
  try {
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    const old = e => e.matches('del,s,strike') || /\b(old|was|compare|strike|list-?price)\b/i.test(e.getAttribute('class') || '');
    const read = (e, skip) => {
      let out = '';
      for (const c of e.childNodes) {
        if (c.nodeType === 3) out += c.textContent;
        else if (c.nodeType === 1 && c !== skip && !/^(SCRIPT|STYLE|TEMPLATE)$/.test(c.tagName) && !old(c)) out += ' ' + read(c, skip) + ' ';
      }
      return out;
    };
    const row = r => {
      const links = [...r.querySelectorAll('a[href]')].filter(a => clean(a.textContent))
        .sort((x, y) => clean(y.textContent).length - clean(x.textContent).length);
      const n = r.querySelector('h1,h2,h3,h4,h5,h6') || links[0] || r.querySelector('b,strong,td,[class*=title],[class*=name]');
      if (!n) return null;
      const titled = n.getAttribute('title') || (n.querySelector('a[title]') || {title: ''}).title;
      return {name: clean(titled || n.textContent).slice(0, 80), text: clean(read(r, n)).slice(0, 400)};
    };
    const heads = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')];
    const above = e => {
      let last = null;
      for (const h of heads) if (h.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING && !h.contains(e)) last = h;
      return clean(last && last.textContent).slice(0, 80);
    };
    const groups = [];
    let left = 4000;
    for (const parent of document.body.querySelectorAll('*')) {
      if (--left < 0) break;
      if (parent.children.length < 3 || parent.closest('nav,header,footer,[role=navigation],select,svg')) continue;
      const kinds = new Map();
      for (const c of parent.children) {
        const k = c.tagName + '.' + (c.classList[0] || '');
        kinds.set(k, (kinds.get(k) || []).concat(c));
      }
      for (const all of kinds.values()) {
        const seen = all.length < 3 ? [] : all.filter(r => r.getClientRects().length && /\d/.test(r.textContent)).slice(0, 300);
        if (seen.length < 3) continue;
        const rows = seen.map(row).filter(r => r && r.name);
        if (rows.length >= 3) groups.push({title: above(parent), rows});
      }
    }
    return groups.sort((a, b) => b.rows.length - a.rows.length).slice(0, 8);
  } catch (e) { return []; }
})()
