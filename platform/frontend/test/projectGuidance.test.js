import test from 'node:test'
import assert from 'node:assert/strict'
import {projectGuidance} from '../src/projectGuidance.js'

test('ferroptosis and radioresistance prompts cover all five research questions',()=>{
  const guidance=projectGuidance({
    name:'铁死亡介导癌症放疗抵抗',direction:'肿瘤放射生物学',core_keywords:['铁死亡','放疗抵抗']
  })
  assert.match(guidance.keywords,/铁死亡，放疗抵抗/)
  assert.match(guidance.object,/肿瘤细胞/)
  assert.deepEqual(guidance.angles,['疾病或人群','放疗方式','放疗抵抗','铁死亡机制','癌种或研究场景'])
  assert.match(guidance.prompts.mechanism,/铁死亡与放疗抵抗/)
  assert.match(guidance.prompts.outcome,/指标判断放疗抵抗/)
})

test('ceramic cutting inserts use manufacturing prompts even without a published template',()=>{
  const guidance=projectGuidance({
    name:'陶瓷切削刀片',direction:'材料与制造',core_keywords:['陶瓷刀片','切削加工']
  })
  assert.match(guidance.object,/陶瓷切削刀片/)
  assert.deepEqual(guidance.angles,['刀片材料','制造方式','切削性能','加工对象与应用'])
  assert.match(guidance.prompts.method,/烧结/)
  assert.match(guidance.prompts.context,/切削条件/)
  assert.doesNotMatch(JSON.stringify(guidance),/放疗|癌症|铁死亡/)
})

test('project title, keywords, direction and selected domains independently inform guidance',()=>{
  assert.match(projectGuidance({name:'陶瓷切削刀片'}).keywords,/陶瓷刀片/)
  assert.match(projectGuidance({core_keywords:'铁死亡，放疗抵抗'}).keywords,/铁死亡/)
  assert.match(projectGuidance({direction:'机械加工'}).prompts.method,/制造工艺/)
  assert.match(projectGuidance({name:'方案比较'},['life-science']).object,/患者/)
})

test('unknown and mixed domains use generic questions without unrelated examples',()=>{
  const generic=projectGuidance({name:'方案比较',core_keywords:['效率','成本']})
  assert.equal(generic.keywords,'用逗号分隔关键词')
  assert.equal(generic.object,'填写主要研究对象')
  assert.deepEqual(projectGuidance({name:'方案比较'},['life-science','manufacturing']).angles,generic.angles)
  assert.deepEqual(projectGuidance({name:'陶瓷与肿瘤'}).angles,generic.angles)
})
