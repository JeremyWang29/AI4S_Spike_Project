import test from 'node:test'
import assert from 'node:assert/strict'
import {conceptRows,applyEntries,coreSubjects,newSynonym,serialize} from '../src/graphTerms.js'

test('reviewed translations and explicit plural variants keep individually editable records',()=>{
  const row=(id,term,source,extra={})=>({id,term,source_position:source,graph_version:'V3',parent_keyword:'陶瓷刀片',relation:'synonym',...extra})
  const rows=[row('en','ceramic cutting insert','review#A01'),row('zh','陶瓷切削刀片','review#A01'),
    row('pl','ceramic cutting inserts','review#A03',{definition:'复数变体'}),
    row('b','陶瓷刀具','review#A01',{relation:'broader'}),row('x','其他词','review')]
  const cards=conceptRows(applyEntries(rows,{}))
  assert.deepEqual(cards.map(c=>c.entries.map(e=>e.key)),[['zh','en','pl'],['b'],['x']])
  assert.equal(conceptRows(applyEntries([...rows,row('amb','其他译法','review#A01')],{})).some(c=>c.entries.some(e=>e.key==='zh')&&c.entries.some(e=>e.key==='en')),false)
})

test('a narrower concept owns multiple synonym edges across scripts and evidence sources',()=>{
 const row=(id,parent_keyword,relation,term,source_position)=>({id,parent_keyword,relation,term,source_position,graph_version:'v1'})
 const child='氧化铝基刀片'
 const rows=[row('cn','陶瓷刀片','narrower',child,'audit#A06'),
   row('en','陶瓷刀片','narrower','alumina-based insert','audit#A06'),
   row('a',child,'synonym','Al2O3 insert','研究者意见'),
   row('b',child,'synonym','Al2O3刀片','研究者意见'),
   row('c','陶瓷刀片','narrower','氧化铝-氧化锆刀片','audit#A07')]
 const cards=conceptRows(applyEntries(rows,{}))
 const concept=cards.find(c=>c.key==='cn')
 assert.deepEqual([...concept.entries,...concept.aliases].map(e=>e.row.term),
   [child,'alumina-based insert','Al2O3 insert','Al2O3刀片'])
 assert.deepEqual(concept.aliases.map(e=>[e.row.parent_keyword,e.row.relation]),[[child,'synonym'],[child,'synonym']])
 assert.deepEqual(cards.find(c=>c.key==='c').aliases,[])
})

test('adding a synonym to a child preserves the core list through draft and publication',()=>{
 const root='陶瓷刀片',child='氧化铝基刀片'
 const base=[{id:'child',parent_keyword:root,relation:'narrower',term:child}]
 const keywords=[root,'切削加工']
 const alias={...newSynonym(child),term:'Al2O3刀片'}
 const edits={local:{before:null,after:alias}}
 for(const entries of [applyEntries(base,{}),applyEntries(base,edits),applyEntries([...base,{...alias,id:'published'}],{})]){
   assert.deepEqual(coreSubjects(keywords,entries),keywords)
 }
 assert.deepEqual(serialize(edits).changes,[{op:'add',...alias}])
 assert.deepEqual(coreSubjects([...keywords,child],applyEntries(base,edits)),[...keywords,child])
})
