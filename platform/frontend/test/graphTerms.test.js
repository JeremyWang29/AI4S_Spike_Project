import test from 'node:test'
import assert from 'node:assert/strict'
import {conceptRows,applyEntries} from '../src/graphTerms.js'

test('reviewed translations and explicit plural variants keep individually editable records',()=>{
  const row=(id,term,source,extra={})=>({id,term,source_position:source,graph_version:'V3',parent_keyword:'陶瓷刀片',relation:'synonym',...extra})
  const rows=[row('en','ceramic cutting insert','review#A01'),row('zh','陶瓷切削刀片','review#A01'),
    row('pl','ceramic cutting inserts','review#A03',{definition:'复数变体'}),
    row('b','陶瓷刀具','review#A01',{relation:'broader'}),row('x','其他词','review')]
  const cards=conceptRows(applyEntries(rows,{}))
  assert.deepEqual(cards.map(c=>c.entries.map(e=>e.key)),[['zh','en','pl'],['b'],['x']])
  assert.equal(conceptRows(applyEntries([...rows,row('amb','其他译法','review#A01')],{})).some(c=>c.entries.some(e=>e.key==='zh')&&c.entries.some(e=>e.key==='en')),false)
})
