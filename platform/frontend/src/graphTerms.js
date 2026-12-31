export const relations={synonym:'同义词',narrower:'下位词',broader:'上位词',related:'相关词'}
export const fields={parent_keyword:'核心词',relation:'关系',term:'词名',source_position:'来源或依据',definition:'说明'}
export const pathOf=r=>[r.parent_keyword,relations[r.relation],r.term].join(' → ')
export const fieldValue=(row,key)=>key==='relation'?relations[row?.relation]||'—':row?.[key]||'—'
export const differences=(before,after)=>Object.keys(fields).filter(k=>(before?.[k]||'')!==(after?.[k]||''))
export const valuesOf=r=>Object.fromEntries(Object.keys(fields).map(k=>[k,r[k]?.trim()||'']))
export function applyEntries(base,edits){
  const rows=base.map(r=>({key:r.id,before:r,after:r}))
  const lookup=new Map(rows.map(r=>[r.key,r]))
  for(const [key,e] of Object.entries(edits)){
    if(lookup.has(key))Object.assign(lookup.get(key),e)
    else rows.push({key,...e})
  }
  return rows.map(r=>({...r,row:r.after||r.before}))
}
// Project keywords always remain selectable. Other graph roots can be
// browsed directly, while concepts reached through an existing edge stay nested.
export function coreSubjects(keywords, entries) {
  const nested = new Set(entries.map(e=>e.row.term))
  const roots = entries.map(e=>e.row.parent_keyword).filter(word=>!nested.has(word))
  return [...new Set([...keywords,...roots])]
}

export function newSynonym(subject) {
  return {parent_keyword:subject,relation:'synonym',term:'',definition:'',source_position:'研究者手动补充'}
}

export function serialize(edits){
  const entries=Object.entries(edits)
  return {changes:entries.map(([key,e])=>!e.after?{op:'remove',id:key}:e.before?
    {op:'update',id:key,...valuesOf(e.after)}:{op:'add',...valuesOf(e.after)}),
    groups:entries.map(([,e])=>e.group||'')}
}


const hasChinese = term => /\p{Script=Han}/u.test(term)
const english = term => /[a-z]/i.test(term) && !hasChinese(term)

// Pair only opposite-language labels from the same indexed source entry.
export function conceptRows(entries) {
  const sources = new Map()
  const cards = []
  for (const entry of entries) {
    const r = entry.row
    const card = {row:r, key:entry.key, entries:[entry]}
    cards.push(card)
    if (!r.source_position?.match(/#[^#\s]+$/) || entry.before !== entry.after) continue
    const key = JSON.stringify([r.parent_keyword,r.relation,r.graph_version,r.source_position])
    if (!sources.has(key)) sources.set(key,[])
    sources.get(key).push(card)
  }
  const hidden = new Set()
  for (const group of sources.values()) {
    if (group.length !== 2) continue
    const zh = group.find(c=>hasChinese(c.row.term))
    const en = group.find(c=>english(c.row.term))
    if (zh && en) {
      zh.entries.push(en.entries[0])
      hidden.add(en.key)
    }
  }
  // Fold a plural spelling only when the reviewed record explicitly identifies it.
  const singulars = new Map()
  const formKey = (r,word)=>JSON.stringify([r.parent_keyword,r.relation,r.graph_version,word.toLowerCase()])
  for (const card of cards.filter(c=>!hidden.has(c.key))) {
    for (const e of card.entries.filter(e=>english(e.row.term)&&e.before===e.after))
      singulars.set(formKey(e.row,e.row.term),card)
  }
  for (const card of cards.filter(c=>!hidden.has(c.key)&&c.entries.length===1)) {
    const r=card.row
    if (!english(r.term)||!r.term.endsWith('s')||!r.definition?.includes('复数变体')||card.entries[0].before!==card.entries[0].after) continue
    const singular=singulars.get(formKey(r,r.term.slice(0,-1)))
    if (singular) { singular.entries.push(card.entries[0]); hidden.add(card.key) }
  }
  const visible=cards.filter(c=>!hidden.has(c.key))
  // A narrower concept is also a subject in its own right. Follow only its
  // direct synonym edges; keep their original identifiers and relation type.
  const synonyms=new Map()
  for(const e of entries){
    if(!e.after||e.after.relation!=='synonym')continue
    const word=e.after.parent_keyword
    if(!synonyms.has(word))synonyms.set(word,[])
    synonyms.get(word).push(e)
  }
  for(const card of visible){
    card.aliases=[]
    if(card.row.relation!=='narrower'||!card.entries[0].after)continue
    const seen=new Set(card.entries.map(e=>e.row.term.toLowerCase()))
    for(const e of synonyms.get(card.row.term)||[]){
      if(seen.has(e.row.term.toLowerCase()))continue
      seen.add(e.row.term.toLowerCase())
      card.aliases.push(e)
    }
  }
  return visible
}
