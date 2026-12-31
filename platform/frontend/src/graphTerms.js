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
export function serialize(edits){
  const entries=Object.entries(edits)
  return {changes:entries.map(([key,e])=>!e.after?{op:'remove',id:key}:e.before?
    {op:'update',id:key,...valuesOf(e.after)}:{op:'add',...valuesOf(e.after)}),
    groups:entries.map(([,e])=>e.group||'')}
}

