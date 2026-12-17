"""Offline article and archive renderer. All user and source content is text."""

import hashlib
from html import escape
from pathlib import Path
from urllib.parse import urlsplit


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected nonempty text")
    return escape(value)


def page(title, content, script):
    css = Path(__file__).with_name("editorial.css").read_text(encoding="utf-8")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{text(title)}</title><style>{css}</style></head>
<body><header><b class="logo">LUMOS</b>{content}<script>{script}</script></body></html>"""


def art(topic):
    bend = 80 + hashlib.sha256(topic.encode()).digest()[0] % 160
    if any(term in topic.lower() for term in ("retry", "retries", "backoff")):
        loops = "".join(
            f'<ellipse cx="{x}" cy="98" rx="{r}" ry="{r * 0.9}" stroke="{color}" transform="rotate({r} {x} 98)"/>'
            for x, color in [(110, "#a43c20"), (240, "#22625b")]
            for r in range(20 + bend % 16, 104, 3)
        )
        return '<svg viewBox="0 0 360 200" fill="none" aria-hidden="true">' + loops + "</svg>"
    paths = []
    for c, offset in (("#a43c20", 10), ("#22625b", 110)):
        for y in range(offset, offset + 80, 3):
            paths.append(
                f'<path stroke="{c}" d="M0 {y} C{bend} {y} {360 - bend} {200 - y} 360 {200 - y}"/>'
            )
    return '<svg viewBox="0 0 360 200" fill="none" aria-hidden="true">' + "".join(paths) + "</svg>"


def flow(labels):
    if not isinstance(labels, list) or not 2 <= len(labels) <= 10:
        raise ValueError("flow needs 2–10 steps")
    height = len(labels) * 56
    svg = f'<svg class="diagram" viewBox="0 0 380 {height}" role="img"><title>'
    svg += " → ".join(map(text, labels)) + "</title>"
    for i, label in enumerate(labels):
        if len(label) > 32:
            raise ValueError("use short flow labels")
        color = "#22625b" if i % 2 else "#a43c20"
        svg += f'<g transform="translate(0 {56 * i})">'
        if i:
            svg += '<path d="M190 -16V-2l-5 -6m5 6l5 -6" stroke="currentColor" fill="none"/>'
        svg += f'<rect width="380" height="40" rx="5" fill="{color}"/><text x="190" y="26" text-anchor="middle" fill="white" font-size="15">{text(label)}</text></g>'
    return svg + "</svg>"


def reference(n, record):
    src = record["source"]
    link = text(src)
    if urlsplit(src).scheme in ("http", "https"):
        link = f'<a href="{link}" target="_blank" rel="noopener noreferrer">{link} ↗</a>'
    return f"""<details id="ref-{record["id"]}"><summary>[{n}] {record["id"]} · {text(record["claim"])}</summary>
    <div><b>{text(record["revision"])}</b> · {link}<blockquote>{text(record["excerpt"])}</blockquote>
    {text(record["review"])}</div></details>"""


def render(data, records, plan):
    by_id = {r["id"]: r for r in records}
    if any(r["status"] == "pending" for r in records):
        raise ValueError("complete evidence review first")
    cited = {}
    sections = []

    def claim(item, conflict=False):
        label = item["confidence"]
        ids = item["ids"]
        if label not in ("Verified", "Inferred", "Disputed", "Unverified"):
            raise ValueError("unknown confidence")
        if (label == "Disputed") != conflict or not isinstance(ids, list):
            raise ValueError("use Disputed only for conflicts")
        if not ids and label != "Unverified":
            raise ValueError("missing citation")
        links = ""
        for key in ids:
            r = by_id.get(key)
            if not r or not (r["status"] == "supported" or conflict and r["status"] == "disputed"):
                raise ValueError(f"uncitable evidence {key}")
            n = cited.setdefault(key, len(cited) + 1)
            links += f'<sup><a href="#ref-{key}" data-cite="{key}">[{n}]</a></sup> '
        return f"<small>{label}</small><p>{text(item['text'])} {links}</p>"

    def add(key, title, body):
        sections.append((key, text(title), body))

    if type(data.get("partial", False)) is not bool:
        raise ValueError("partial must be boolean")
    if not isinstance(data.get("topics", []), list):
        raise TypeError("topics must be a list")
    topics = " · ".join(map(text, data.get("topics", [])))
    partial = bool(plan["gaps"] or data.get("partial"))
    lead = "<strong>Partial coverage · See limits</strong><br>" if partial else ""
    add("answer", "Decision", lead + '<div class="lead">' + claim(data["answer"]) + "</div>")
    if not data["findings"]:
        raise ValueError("no findings")
    add("findings", "Findings", "".join(map(claim, data["findings"])))
    if data.get("changes"):
        body = ""
        for change in data["changes"]:
            body += f"<h3>{text(change['item'])}</h3>"
            body += claim({"confidence": "Inferred", "text": change["text"] + " " + change["effect"],
                           "ids": change["before"] + change["after"]})
        add("changes", "Material changes", body)
    if data.get("conflicts"):
        add("conflicts", "Conflicts", "".join(claim(x, True) for x in data["conflicts"]))
    if data.get("table"):
        table = data["table"]
        if not table["headers"] or not table["rows"]:
            raise ValueError("empty comparison")
        headers = "".join(f"<th>{text(s)}</th>" for s in table["headers"])
        rows = ""
        for row in table["rows"]:
            if len(row) != len(table["headers"]):
                raise ValueError("uneven comparison")
            rows += "<tr>" + "".join(f"<td>{claim(c)}</td>" for c in row) + "</tr>"
        add(
            "comparison",
            "Comparison",
            f'<div class="table-wrap" tabindex="0"><table><tr>{headers}</tr>{rows}</table></div>',
        )
    if data.get("scenarios"):
        buttons, panels = "", ""
        for i, scenario in enumerate(data["scenarios"]):
            buttons += f'<button data-index="{i}">{text(scenario["label"])}</button>'
            panels += f'<div data-panel="{i}"><h3>{text(scenario["label"])}</h3>{claim(scenario)}</div>'
        add("cases", "Workloads", f'<div class="case"><div class="switch">{buttons}</div>{panels}</div>')
    if data.get("flow"):
        add("flow", "Process", flow(data["flow"]) + claim(data["caption"]))
    if data.get("code"):
        add("code", "Illustrative code", f"<pre>{text(data['code'])}</pre>")
    add("limits", "Limits", f"<p>{text(data['limits'])}</p>")
    if not cited:
        raise ValueError("report cites no evidence")
    add("references", "References", "".join(reference(n, by_id[k]) for k, n in cited.items()))
    nav = "".join(f'<a href="#{k}">{i:02}　{t}</a>' for i, (k, t, _) in enumerate(sections, 1))
    body = "".join(f'<section id="{k}"><h2>{t}</h2>{s}</section>' for k, t, s in sections)
    content = f"""<button id="copy">Copy question</button></header><main><nav>{nav}</nav><article>
    <div class="hero"><small>{text(plan["created"][:10])} · {topics or "Research"}</small>
    <h1>{text(data["title"])}</h1>{art(data["title"])}
    <div class="sub" id="question">{text(plan["question"])}</div></div>{body}
    <footer><a href="#">Back to top ↑</a></footer></article></main>
    <dialog><div></div><form method="dialog"><button>Close</button></form></dialog>"""
    return page(data["title"], content, ARTICLE_JS)


ARTICLE_JS = """
const all = s => [...document.querySelectorAll(s)];
const modal = document.querySelector('dialog');
all('[data-cite]').forEach(a => a.onclick = e => {
  const ref = document.getElementById(a.hash.slice(1));
  ref.open = true;
  if (!modal.showModal) return;
  e.preventDefault();
  modal.firstElementChild.replaceChildren(ref.cloneNode(true));
  modal.firstElementChild.firstChild.removeAttribute('id');
  modal.showModal();
});
const buttons = all('[data-index]');
buttons.forEach(b => b.onclick = () => {
  buttons.forEach(x => x.setAttribute('aria-pressed', x===b));
  all('[data-panel]').forEach(x => x.hidden = x.dataset.panel !== b.dataset.index);
});
buttons[0]?.click();
document.querySelector('#copy').onclick = async function(){
  const q = document.querySelector('#question').textContent;
  try {await navigator.clipboard.writeText(q);this.textContent='Copied'}
  catch {prompt('Copy question',q)}
};
const links = all('nav a');
function mark(){
  const active = links.filter(a => document.getElementById(a.hash.slice(1)).getBoundingClientRect().top<=120).pop() || links[0];
  links.forEach(a=>a.classList.toggle('active',a===active));
}
addEventListener('scroll',mark);mark();
"""


def archive(items):
    options = "".join(f"<option>{text(p)}</option>" for p in sorted({m["project"] for m in items}))
    body = f"""Research library</header><main class="archive"><h1>Research <i>library</i></h1>
    <form class="filters"><label>Environment<select name="env"><option value="personal">Personal</option>
    <option value="sandbox">Sandbox</option></select></label><label>Search<input type="search" name="query"></label>
    <label>Project<select name="project"><option value="">All projects</option>{options}</select></label>
    <label>From<input type="date" name="start"></label><label>Until<input type="date" name="end"></label>
    <button type="reset">Reset</button></form>
    <p>Each environment keeps pinned reports, protected baselines and the 30 newest remaining reports.
    Older reports without protection may be removed on the next publication.</p>
    <p role="status"></p>"""
    for pin, heading in [(True, "Pinned"), (False, "Recent")]:
        body += f"<div class='group'><small>{heading}</small>"
        for m in items:
            if m["pinned"] != pin:
                continue
            env, key, date = m["environment"], m["id"], text(m["published"][:10])
            project = text(m["project"])
            topics = " · ".join(map(text, m["topics"]))
            op = "unpin" if pin else "pin"
            body += f"""<section data-env="{env}" data-project="{project}" data-date="{date}">
            <small>{date} · {project} · {m["state"]}</small>
            <h2><a href="{env}/{key}/report.html">{text(m["title"])}</a></h2>
            <p>{text(m["summary"])}</p><p>{topics}</p><code>$lumos {op} {key}</code><br><code>/lumos {op} {key}</code></section>"""
        body += "</div>"
    return page("Lumos library", body + "</main>", ARCHIVE_JS)


ARCHIVE_JS = """
const form=document.querySelector('form');
function filter(){
  const {env,query,project,start,end}=Object.fromEntries(new FormData(form));
  let total=0, shown=0;
  document.querySelectorAll('section').forEach(s=>{
    const d=s.dataset;
    if(d.env===env) total++;
    s.hidden = d.env!==env || (project && d.project!==project) ||
      (start && d.date<start) || (end && d.date>end) ||
      !s.textContent.toLowerCase().includes(query.trim().toLowerCase());
    if(!s.hidden) shown++;
  });
  document.querySelectorAll('.group').forEach(g=>g.hidden=!g.querySelector('section:not([hidden])'));
  document.querySelector('[role=status]').textContent=shown ? shown+(shown===1?' report':' reports') :
    total ? 'No matches. Reset the filters.' : 'No reports in this environment yet.';
}
form.oninput=filter;form.onreset=()=>setTimeout(filter);form.onsubmit=e=>e.preventDefault();filter();
"""
