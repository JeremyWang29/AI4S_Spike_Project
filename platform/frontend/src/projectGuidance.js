import {normalizeKeywords} from './workflow.js'

const generic = {
  object: '填写主要研究对象',
  keywords: '用逗号分隔关键词',
  angles: ['研究对象', '研究方法', '主要结果', '应用场景'],
  prompts: {
    object: '你主要研究什么对象？',
    mechanism: '你希望解释什么现象或关系？',
    method: '你关注什么方法或干预？',
    outcome: '你最关心什么结果？',
    context: '研究涉及哪些场景或人群？'
  }
}

const life = {
  object: '例如：患者群体、细胞或动物模型',
  keywords: '用逗号分隔，例如：疾病名称，治疗方法',
  angles: ['疾病或人群', '干预方式', '研究结局', '生物机制', '研究场景'],
  prompts: {
    object: '研究涉及哪种疾病、哪类人群或哪种实验模型？',
    mechanism: '你想核查哪种生物机制或调控关系？',
    method: '要比较哪些治疗、暴露或实验方法？',
    outcome: '用哪些指标判断干预效果？',
    context: '研究是在临床、动物实验还是细胞实验中开展？'
  }
}

const materials = {
  object: '例如：材料、零件或产品',
  keywords: '用逗号分隔，例如：材料名称，制造工艺',
  angles: ['材料', '制造方式', '性能', '应用场景'],
  prompts: {
    object: '要研究哪种材料、零件或产品？',
    mechanism: '你想解释哪种材料性能变化或失效原因？',
    method: '需要比较哪些制造工艺或测试方法？',
    outcome: '关注强度、耐磨性还是其他性能指标？',
    context: '产品用于什么场景？有哪些工作条件？'
  }
}

const radiation = {
  ...life,
  object: '例如：某种癌症患者或肿瘤细胞',
  keywords: '用逗号分隔，例如：铁死亡，放疗抵抗',
  angles: ['疾病或人群', '放疗方式', '放疗抵抗', '铁死亡机制', '癌种或研究场景'],
  prompts: {
    object: '你关注哪种癌症、哪类患者或哪种肿瘤模型？',
    mechanism: '你想核查铁死亡与放疗抵抗之间的哪种关系？',
    method: '关注哪种放疗方式或联合干预？',
    outcome: '用什么指标判断放疗抵抗？',
    context: '研究涉及哪些癌种、患者群体或实验场景？'
  }
}

const cutting = {
  ...materials,
  object: '例如：氧化铝陶瓷切削刀片',
  keywords: '用逗号分隔，例如：陶瓷刀片，切削加工',
  angles: ['刀片材料', '制造方式', '切削性能', '加工对象与应用'],
  prompts: {
    object: '你关注哪种陶瓷刀片？可以填写材料成分或刀片类型。',
    mechanism: '你想研究刀片磨损、崩刃或断裂的哪些原因？',
    method: '要比较哪些成型、烧结工艺或切削试验方法？',
    outcome: '关注刀具寿命、磨损量还是工件表面质量？',
    context: '刀片用于加工什么材料？关注哪些切削条件？'
  }
}

const lifePattern = /生命科学|生物学|肿瘤|癌症|放疗|铁死亡|细胞|医学|患者|life[-_ ]?science|ferroptosis|radiotherapy|radioresistance|oncology/i
const materialPattern = /材料科学|材料工程|制造|机械加工|切削|刀片|陶瓷|烧结|manufactur|materials?[-_ ]?science|ceramic|cutting tool/i

function domainOf(text) {
  const bio = lifePattern.test(text)
  const manufacturing = materialPattern.test(text)
  if (bio === manufacturing) return null
  return bio ? life : materials
}

export function projectGuidance(project, domains = []) {
  const keywords = normalizeKeywords(project.core_keywords)
  const topic = [project.name, ...keywords].join(' ')
  const domain = domains.length === 1
    ? domainOf(domains[0])
    : domains.length ? null : domainOf([topic, project.direction].join(' '))
  let guidance = domain || generic
  if (domain === life && /铁死亡|ferroptosis/i.test(topic) && /放疗|radioresistance|radiotherapy/i.test(topic)) {
    guidance = radiation
  }
  if (domain === materials && /陶瓷|ceramic/i.test(topic) && /切削|刀片|cutting/i.test(topic)) {
    guidance = cutting
  }
  const subject = project.name?.trim() || keywords.join('、')
  return {
    ...guidance,
    subject,
    prompts: Object.fromEntries(Object.entries(guidance.prompts).map(([field, prompt]) =>
      [field, subject ? '围绕“' + subject + '”，' + prompt : prompt]))
  }
}
