"""Rebuild the offline editorial desk from team.json and public research notes."""
from __future__ import annotations

from base64 import b64encode
import csv
from datetime import date
from hashlib import sha256
from html import escape
from pathlib import Path
import re
from urllib.parse import quote, urlsplit

from . import team
from .profiles import _checked
from .storage import private_write


REGIONS = {
    "de": ("Deutsch", "DACH"),
    "es": ("Spanisch", "Lateinamerika & Spanien"),
    "en": ("Englisch", "International"),
}
FIELDS = {"platform", "handle", "category", "followers", "views", "source",
          "checked", "language_evidence", "ai_evidence"}
PROJECT_FILES = {
    "posts": {"post.md": "Beitrag", "post.png": "PNG", "post.webp": "WebP"},
    "reels": {"storyboard.md": "Storyboard", "guion.md": "Storyboard", "produktion.md": "Storyboard"},
}


def _read(path: Path) -> list[dict]:
    records = []
    with _checked(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        if not FIELDS.issubset(fields) or len(set(fields)) != len(fields):
            raise ValueError(f"{path}: Ungültige Spalten in Zeile 1.")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}: Falsche Spaltenzahl in Zeile {reader.line_num}.")
            data = {field: row[field].strip() for field in FIELDS}
            try:
                data["checked"] = date.fromisoformat(data["checked"]) if data["checked"] else None
                for key in ("followers", "views"):
                    if data[key] and not re.fullmatch(r"[0-9]+", data[key]):
                        raise ValueError
                    data[key] = int(data[key]) if data[key] else None
            except ValueError:
                raise ValueError(f"{path}: Ungültiges Datum oder Zahl in Zeile {reader.line_num}.") from None
            records.append(data)
    return records


def _link(url: str) -> str:
    """Only allow explicit HTTP(S) addresses, never user-provided local links."""
    if re.search(r'[\s\x00-\x1f\\<>"\x7f]', url):
        return ""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None:
            return ""
    except ValueError:
        return ""
    label = escape(parts.hostname.removeprefix("www."))
    return (f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
            f'{label} <span aria-hidden="true">↗</span></a>')


def _evidence(value: str) -> str:
    # Link the URLs that were recorded inside the evidence fields too.
    parts = re.split(r"(https?://[^\s;]+)", value)
    return "".join((_link(part) if i % 2 else "") or escape(part)
                   for i, part in enumerate(parts)) or "Noch kein Beleg"


def _entry(record: dict, key: str, rank: int, prefix: str, lang: str) -> str:
    sources = dict.fromkeys(url.strip() for url in record["source"].split("|"))
    links = "".join(_link(url) for url in sources) or "Quelle offen"
    handle = escape(record["handle"].lstrip("@"))
    category = escape(record["category"] or "Ohne Kategorie")
    checked = record["checked"]
    stamp = checked.strftime("%d.%m.%Y") if checked else "Offen"
    metric = f'{record[key]:,}'.replace(",", ".") if key else "–"
    detail_id = f"{prefix}-{rank}"
    return f"""
<tbody data-category="{category}">
  <tr>
    <td class="rank">{rank:02}</td>
    <th scope="row">@{handle}<small>{escape(record["platform"])}</small></th>
    <td class="category" lang="{lang}">{category}</td>
    <td class="value">{metric}</td>
    <td class="sources">{links}</td>
    <td class="stamp">{stamp}</td>
    <td class="more"><button aria-expanded="false" aria-controls="{detail_id}" aria-label="Belege für @{handle}">Belege</button></td>
  </tr>
  <tr id="{detail_id}" hidden><td colspan="7"><dl>
    <div><dt>Sprache</dt><dd lang="{lang}">{_evidence(record["language_evidence"])}</dd></div>
    <div><dt>KI-Einsatz</dt><dd lang="{lang}">{_evidence(record["ai_evidence"])}</dd></div>
  </dl></td></tr>
</tbody>"""


def _daily_links(name: str) -> str:
    links = []
    folder = team.AGENTS / name / "analysis"
    for path in sorted(folder.glob("????-??-??.md"), reverse=True):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            stamp = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if path.stem != stamp.isoformat():
            continue
        links.append(f'<a href="{name}/analysis/{path.name}">{stamp:%d.%m.%Y} ↗</a>')
        if len(links) == 2:
            break
    if not links:
        return ""
    return '<div class="daily"><b>Tagesanalysen mit Quellen</b>' + "".join(links) + '</div>'


def _profile(handle: str) -> str:
    base = f"../profiles/{handle}"
    groups = []
    latest = {}
    total = 0
    for kind, label in (("posts", "Posts"), ("reels", "Reels")):
        root = team.AGENTS.parent / "profiles" / handle / kind
        if root.resolve() != root.absolute() or not root.is_dir():
            continue
        links = []
        # Dated daily folders come first, followed by the undated pilot projects.
        projects = sorted(root.iterdir(), key=lambda p: (bool(re.match(r"\d{4}-\d{2}-\d{2}", p.name)), p.name),
                          reverse=True)
        for path in projects:
            if path.name.startswith(".") or path.is_symlink() or not path.is_dir():
                continue
            href = f"{base}/{kind}/{quote(path.name)}/"
            files = {f.name.casefold(): f for f in path.iterdir() if not f.is_symlink() and f.is_file()}
            assets = []
            for filename, title in PROJECT_FILES[kind].items():
                if filename not in files:
                    continue
                url = href + quote(files[filename].name)
                assets.append(f'<a href="{url}">{title}</a>')
                shortcut = "Bild" if title in ("PNG", "WebP") else title
                latest.setdefault(shortcut, f'<a href="{url}" title="{escape(path.name)}">{shortcut} ↗</a>')
            links.append(f'<div class="project"><a href="{href}">{escape(path.name)}</a>{"".join(assets)}</div>')
        total += len(links)
        groups.append(f'<div><a href="{base}/{kind}/"><b>{label} ({len(links)})</b></a>{"".join(links)}</div>')
    shortcuts = '<div class="latest">' + "".join(latest.values()) + '</div>' if latest else ""
    return f"""<div class="profile">
      <div class="identity">
        <a href="{base}/index.html"><img src="{base}/profile.png" alt="" width="40" height="40">@{handle}</a>
        {shortcuts}
      </div>
      <details><summary>Alle Projekte ({total})</summary><div class="folders">{''.join(groups)}</div></details>
    </div>"""


def _panel(name: str, handle: str, lang: str, records: list[dict]) -> str:
    controls, lists = [], []
    groups = [("followers", "Follower"), ("views", "Videoaufrufe")]
    unmeasured = [r for r in records if r["followers"] is None and r["views"] is None]
    if unmeasured:
        groups.append(("", "Ohne Zahlen"))
    for key, label in groups:
        group = (sorted((r for r in records if r[key] is not None), key=lambda r: -r[key])
                 if key else unmeasured)
        prefix = f"{name}-{key or 'unknown'}"
        controls.append(f'<button aria-controls="{prefix}" aria-pressed="false">{label} <b>{len(group)}</b></button>')
        rows = "".join(_entry(r, key, i, prefix, lang) for i, r in enumerate(group, start=1))
        heading = (f'<th class="metric" aria-sort="descending">{label} ↓</th>'
                   if key else '<th class="metric">Ohne Zahlen</th>')
        lists.append(f"""
<div id="{prefix}" class="group">
  <table aria-label="{label} · {name}">
    <thead><tr><th>#</th><th>Creator</th><th>Kategorie</th>{heading}
    <th>Quellen</th><th>Geprüft</th><th>Details</th></tr></thead>
    {rows}
  </table>
  <p class="empty" role="status" hidden></p>
</div>""")
    return f"""
<section id="{name}" role="tabpanel" aria-labelledby="tab-{name}" data-total="{len(records)}">
  <div class="resources">
    <nav aria-label="Aktives Profil">{_profile(handle)}</nav>
    <nav aria-label="Recherchedateien">
      <a href="{name}/analysis/README.md">Analyse ↗</a>
      <a href="{name}/analysis/creators.csv" download>CSV ↓</a>
    </nav>
    {_daily_links(name)}
  </div>
  <div class="title">
    <h2>Recherchekandidaten</h2>
    <output aria-live="polite"></output>
  </div>
  <p>Drittquellen sind teils lückenhaft und Zahlen oft gerundet oder historisch.
  Das Prüfdatum gilt für die Quelle, Aufrufe für einzelne Videos.</p>
  <div class="tools">
    <div class="metrics" role="group" aria-label="Kennzahl">{''.join(controls)}</div>
    <input type="search" aria-label="Freitextsuche" placeholder="Creator, Quelle, Beleg …">
    <select aria-label="Kategorie"><option value="">Alle Kategorien</option></select>
  </div>
  {''.join(lists)}
</section>"""


def _hash(content: str) -> str:
    return "sha256-" + b64encode(sha256(content.encode()).digest()).decode()


def build() -> Path:
    """Generate an offline viewer with relative paths to the local media."""
    _checked(team.AGENTS / "team.json")
    tabs, panels, dates = [], [], []
    for name, config in team.roster().items():
        lang = config["language"]
        language, region = REGIONS[lang]
        records = _read(team.AGENTS / name / "analysis" / "creators.csv")
        dates.extend(r["checked"] for r in records if r["checked"])
        tabs.append(f"""
<button id="tab-{name}" role="tab" class="{lang}" aria-controls="{name}">
  <img src="{name}/avatar.png" alt="">
  <strong>{name}</strong><span>{language}</span><small>{escape(region)}</small>
</button>""")
        handle, = config["handles"]
        panels.append(_panel(name, handle, lang, records))
    latest = max(dates).strftime("%d.%m.%Y") if dates else "offen"
    html = f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:;
  script-src '{_hash(_SCRIPT)}'; style-src '{_hash(_STYLE)}'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>Redaktionsübersicht · Creator-Recherche</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
  <header><h1>Redaktionsübersicht</h1><span>Letzte Quellenprüfung <b>{latest}</b></span></header>
  <div role="tablist" aria-label="Redaktion">{''.join(tabs)}</div>
  {''.join(panels)}
</main>
<script>{_SCRIPT}</script>
</body>
</html>
"""
    target = _checked(team.AGENTS / "index.html")
    private_write(target, html)
    return target


_SCRIPT = """
const tabs = Array.from(document.querySelectorAll('[role=tab]'));
const panelOf = button => document.getElementById(button.getAttribute('aria-controls'));
function activate(chosen) {
  for (const tab of tabs) {
    tab.tabIndex = tab === chosen ? 0 : -1;
    tab.setAttribute('aria-selected', tab === chosen);
    panelOf(tab).hidden = tab !== chosen;
  }
}
for (const [i, tab] of tabs.entries()) {
  tab.onclick = () => activate(tab);
  tab.onkeydown = event => {
    const index = { ArrowRight: i+1, ArrowLeft: i-1, Home: 0, End: tabs.length-1 }[event.key];
    if (index === undefined) return;
    event.preventDefault();
    const next = tabs[(index + tabs.length) % tabs.length];
    activate(next);
    next.focus();
  };
  const panel = panelOf(tab);
  const buttons = Array.from(panel.querySelectorAll('.metrics button'));
  const query = panel.querySelector('input'), category = panel.querySelector('select');
  const count = panel.querySelector('output');
  let rows = [];
  function filter() {
    const term = query.value.trim().toLowerCase();
    let found = 0;
    for (const row of rows) {
      row.hidden = (category.value && category.value !== row.dataset.category)
        || !row.textContent.toLowerCase().includes(term);
      if (!row.hidden) found++;
    }
    count.textContent = found + ' von ' + panel.dataset.total + ' Konten';
    const message = panel.querySelector('.group:not([hidden]) .empty');
    message.hidden = found > 0;
    message.textContent = rows.length ? 'Keine Treffer. Passe die Suche oder die Kategorie an.'
                                      : 'Für diese Kennzahl liegen noch keine Werte vor.';
  }
  function show(button) {
    if (button.getAttribute('aria-pressed') === 'true') return;
    for (const option of buttons) {
      option.setAttribute('aria-pressed', option === button);
      panelOf(option).hidden = option !== button;
    }
    rows = Array.from(panelOf(button).querySelectorAll('tbody'));
    category.length = 1;
    const labels = new Set(rows.map(row => row.dataset.category));
    for (const label of Array.from(labels).sort((a,b) => a.localeCompare(b))) {
      category.add(new Option(label, label));
    }
    filter();
  }
  query.oninput = category.onchange = filter;
  for (const button of buttons) button.onclick = () => show(button);
  for (const button of panel.querySelectorAll('.more button')) {
    button.onclick = () => {
      const detail = panelOf(button);
      detail.hidden = !detail.hidden;
      button.setAttribute('aria-expanded', !detail.hidden);
    };
  }
  show(buttons.find(button => panelOf(button).querySelector('tbody')) || buttons[0]);
}
const linked = tabs.find(tab => '#redaktion-' + panelOf(tab).id === location.hash);
activate(linked || tabs[0]);
"""

_STYLE = """
* { box-sizing:border-box }
[hidden] { display:none !important }
:root { --ink:#14213a; --muted:#526079; --line:#dce1ea; --paper:#f5f6fa; --blue:#304acf }
body { margin:0; color:var(--ink); background:var(--paper); font:1rem/1.5 system-ui,sans-serif }
main { max-width:80rem; margin:auto; padding:2rem clamp(1rem,4vw,3rem) 4rem }
button,input,select { color:inherit; font:inherit; border:1px solid var(--line); background:white; border-radius:.6rem }
a,button,select { cursor:pointer }
a { color:var(--blue); text-decoration:none }
a:hover { text-decoration:underline }
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible { outline:3px solid var(--blue); outline-offset:3px }
header,.resources,nav,.title,.tools,.metrics { display:flex; align-items:center; flex-wrap:wrap; gap:.75rem }
header,.resources,.title { justify-content:space-between }
h1,h2 { margin:0; letter-spacing:-.04em; line-height:1.2 }
h1 { font-size:clamp(1.7rem,4vw,2.4rem) }
h2 { font-size:1.6rem }
header span,output,p,.stamp,small { color:var(--muted); font-size:.875rem }
header b { color:var(--ink); margin-left:.25rem }
[role=tablist] { margin:1.7rem 0 1rem; display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1.15rem }
[role=tab] { position:relative; isolation:isolate; text-align:left; overflow:hidden; padding:1.3rem; height:10rem;
  border:0; border-radius:1rem; color:#111d36; transition:box-shadow .16s }
.de { background:#05c9bd }
.es { background:#fb5a38 }
.en { background:#a9a6fb }
[role=tab]:hover { box-shadow:0 0 0 3px #14213a45 }
[role=tab][aria-selected=true] { box-shadow:0 0 0 3px var(--paper),0 0 0 6px var(--ink) }
[role=tab] img { position:absolute; bottom:0; right:0; z-index:-1; width:min(50%,10rem);
  mask-image:linear-gradient(to right,transparent,#000 17%) }
[role=tab] strong { display:block; font-size:1.6rem; letter-spacing:-.04em }
[role=tab] span { font-weight:550 }
[role=tab] small { display:block; max-width:50%; font-size:.82rem; line-height:1.3; color:inherit }
.resources { padding:.35rem 0 1.4rem; border-bottom:1px solid var(--line); margin-bottom:1.75rem; align-items:start }
nav a { display:flex; align-items:center; gap:.55rem; min-height:2.75rem; font-size:.9rem; font-weight:600 }
nav:first-child { flex:1 1 36rem; min-width:0 }
nav:first-child a { overflow-wrap:anywhere }
nav + nav a { padding:.5rem .85rem; border:1px solid var(--line); background:white; border-radius:.65rem }
nav img { border-radius:50%; object-fit:cover }
.profile { width:100%; min-width:0 }
.identity,.latest,.project { display:flex; flex-wrap:wrap; align-items:center; gap:0 1rem }
.identity > a,.project a:first-child { color:inherit }
.latest a { font-size:.85rem; min-height:2.1rem }
summary { cursor:pointer; padding:.2rem 0 .4rem; color:var(--blue); font-size:.875rem }
summary:hover { text-decoration:underline }
.folders { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,17rem),1fr)); gap:.8rem; padding:.5rem 0 }
.folders > div { background:white; border:1px solid var(--line); padding:.3rem .85rem; border-radius:.6rem }
.profile details a { min-height:2rem; font-size:.85rem; font-weight:400 }
.project { border-top:1px solid var(--line); padding:.3rem 0 }
.project a:first-child { width:100%; font-weight:550 }
.daily { display:flex; flex-wrap:wrap; gap:.3rem 1rem; width:100%; align-items:center; font-size:.875rem }
.daily a { padding:.25rem 0 }
.title { gap:.3rem }
p { margin:.6rem 0 1.4rem; max-width:82ch }
.tools { font-size:.9rem; margin:1.2rem 0 }
.metrics { margin-right:auto; border-radius:.75rem; background:#e5e9f1; padding:.2rem; gap:.1rem }
.metrics button { border:0; background:none; padding:.62rem .8rem; font-weight:600 }
.metrics button:hover { background:#fdfdff }
.metrics [aria-pressed=true],.metrics [aria-pressed=true]:hover { color:white; background:var(--ink) }
.metrics b { opacity:.8; font-size:.8rem; padding-left:.2rem }
input,select { padding:.55rem .75rem; min-width:0; width:14rem; height:3rem }
input { flex:1 1 11rem; max-width:18rem }
.group { border-radius:.9rem; border:1px solid var(--line); overflow:hidden; background:white }
table { border-collapse:collapse; text-align:left; font-size:.9rem; width:100%; overflow-wrap:anywhere }
thead { color:var(--muted); background:#eceff6; font-size:.8rem }
td,th { padding:.8rem .7rem }
thead th:first-child,.rank { text-align:center; width:5% }
tbody th { width:21% }
tbody { border-top:1px solid var(--line) }
tbody:hover,dl { background:#f9faff }
.rank,.value,.stamp { font-variant-numeric:tabular-nums }
.rank { color:var(--muted) }
th small { display:block; font-weight:400 }
.category { width:20% }
.value,.metric { text-align:right; white-space:nowrap; padding-right:1.8rem }
.value { font-size:1rem; font-weight:700 }
.sources { width:19% }
.sources a { display:block; width:fit-content; padding:.18rem 0 }
.stamp { white-space:nowrap }
.more button { font-size:.85rem; font-weight:600; padding:.5rem .65rem; white-space:nowrap }
.more button:hover,.more [aria-expanded=true] { background:#edf0ff; color:var(--blue) }
.more button:after { content:""; display:inline-block; width:.4rem; height:.4rem; transform:rotate(45deg);
  border:solid currentColor; border-width:0 1.5px 1.5px 0; margin:0 .2rem .18rem .6rem }
.more button[aria-expanded=true]:after { transform:rotate(225deg); margin-bottom:-.06rem }
[colspan] { padding:0 }
dl { display:grid; grid-template-columns:1fr 1fr; gap:1rem; margin:0; padding:1rem 5% 1.4rem }
dt { font-weight:700 }
dd { margin:.2rem 0 0; white-space:pre-line }
.empty { text-align:center; margin:2rem auto; padding:0 1rem }
@media(max-width:66rem) {
  [role=tab] { height:8rem; padding:1rem }
  [role=tab] strong { font-size:1.3rem }
  .tools { display:grid; grid-template-columns:1fr 1fr }
  .metrics { grid-column:1/-1 }
  input,select { width:100%; max-width:none }
  table,tbody,td,th { display:block }
  thead { display:none }
  tbody:first-of-type { border:0 }
  tbody tr:first-child { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:center; gap:.25rem 1rem; padding:1rem }
  td,th,.category,tbody th,.sources { padding:0; width:auto }
  .rank { display:none }
  .value { grid-area:1/2; padding:0; font-size:1.12rem }
  .stamp { grid-area:2/2; text-align:right }
  .more { text-align:right }
}
@media(max-width:52rem) {
  main { padding-top:1.3rem }
  [role=tablist] { gap:.8rem; margin:1.3rem 0 }
  [role=tab] { height:auto; text-align:center; padding:0 0 .6rem; border-radius:.75rem; align-self:stretch }
  [role=tab] img { position:static; display:block; width:100%; mask-image:none }
  [role=tab] strong { font-size:clamp(1rem,3.8vw,1.3rem); margin-top:.3rem }
  [role=tab] span { font-size:.82rem }
  [role=tab] small { margin:.12rem auto 0; font-size:.75rem; min-height:2.6em; max-width:100%; overflow-wrap:anywhere }
  [role=tab][aria-selected=true] { box-shadow:0 0 0 2px var(--paper),0 0 0 4px var(--ink) }
  .resources { margin-bottom:1.25rem; padding-bottom:1rem }
  dl { grid-template-columns:1fr }
}
@media(max-width:35rem) {
  .tools { gap:.6rem; grid-template-columns:1fr }
  .metrics { width:100% }
  .metrics button { padding:.65rem .25rem; font-size:.84rem; flex:1 0 auto }
  h2 { font-size:1.35rem }
  .stamp,th small { font-size:.8rem }
  tbody tr:first-child { padding:.85rem .65rem; column-gap:.5rem }
  .value { font-size:.98rem }
  nav:first-child img { height:2rem; width:2rem }
  nav:first-child a { min-height:2.1rem }
}
"""
