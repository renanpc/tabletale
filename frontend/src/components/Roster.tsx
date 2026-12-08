import { useState } from "react";
import type { CharacterRecord } from "../library";
import { initials } from "../library";
export function Roster({ characters, selected, onSelect, onCreate, disabled }: {
 characters: CharacterRecord[]; selected: string; onSelect: (id: string) => void; onCreate: () => void; disabled: boolean;
}) {
 const [query, setQuery] = useState(""), [tag, setTag] = useState(""), [favorites, setFavorites] = useState(false), [archive, setArchive] = useState("active");
 const tags = [...new Set(characters.flatMap(c => c.tags))].sort();
 const matches = characters.filter(c => (archive === "all" || c.archived === (archive === "archived")) && (!favorites || c.favorite) && (!tag || c.tags.includes(tag)) && `${c.name} ${c.description} ${c.tags.join(" ")}`.toLowerCase().includes(query.toLowerCase())).sort((a, b) => Number(b.favorite) - Number(a.favorite) || a.name.localeCompare(b.name));
 return <aside className="roster panel">
  <div className="section-label">THE CAST <span>{matches.length} / {characters.length}</span></div><h2>Every character,<br />a different story.</h2>
  <button className="primary full" onClick={onCreate} disabled={disabled}>New character</button>
  <label className="sr-only" htmlFor="roster-search">Find a character</label><input id="roster-search" className="search" placeholder="Find a character…" value={query} onChange={e => setQuery(e.target.value)} />
  <div className="roster-filters"><label>Tags<select aria-label="Filter by tag" value={tag} onChange={e => setTag(e.target.value)}><option value="">All tags</option>{tags.map(t => <option key={t}>{t}</option>)}</select></label>
   <label>Show<select aria-label="Character archive filter" value={archive} onChange={e => setArchive(e.target.value)}><option value="active">Active</option><option value="archived">Archived</option><option value="all">All</option></select></label>
   <label className="checkbox"><input type="checkbox" checked={favorites} onChange={e => setFavorites(e.target.checked)} /> Favorites only</label></div>
  <nav aria-label="Characters">{matches.map(c => <button key={c.id} className={`character ${selected === c.id ? "selected" : ""}`} aria-pressed={selected === c.id} onClick={() => onSelect(c.id)}>
   <span className="avatar ochre">{c.portrait_url ? <img src={c.portrait_url} alt="" /> : initials(c.name)}</span><span><strong>{c.name} {c.favorite && "★"}</strong><small>{c.archived ? "Archived" : c.has_draft ? "Draft saved" : `Profile v${c.revision}`}</small><small>{c.voice_name ?? "Voice not assigned"}</small></span>
  </button>)}{!matches.length && <p className="muted empty-note">No matching characters. Create one or change your filters.</p>}</nav>
  <div className="roster-note"><span className="small-label">SAVED ON THIS COMPUTER</span><p>Profiles and drafts live in your local library. Selecting a character never starts a conversation.</p></div>
 </aside>;
}

