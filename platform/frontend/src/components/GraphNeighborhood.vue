<script setup>
import {computed,ref,watch} from 'vue'
import {relations,pathOf,conceptRows} from '../graphTerms.js'
const props=defineProps({rows:Array,center:String})
const emit=defineEmits(['open','center'])
const expanded=ref({})
watch(()=>props.center,()=>expanded.value={})
const cards=computed(()=>conceptRows(props.rows))
const branches=computed(()=>Object.entries(relations).map(([key,label])=>({
 key,label,edges:cards.value.filter(e=>e.row.relation===key&&(e.row.parent_keyword===props.center||e.entries.some(word=>word.row.term===props.center)))
})).filter(g=>g.edges.length))
const neighbor=e=>e.row.parent_keyword===props.center?e.row.term:e.row.parent_keyword
</script>
<template>
<section class="map" aria-label="一层关系图">
 <strong class="center">{{center}}</strong>
 <div class="branches"><section v-for="g in branches" :key="g.key" class="branch">
  <button class="branch-title" :aria-expanded="!!expanded[g.key]" @click="expanded[g.key]=!expanded[g.key]">{{g.label}} · {{g.edges.length}} {{expanded[g.key]?'−':'＋'}}</button>
  <div v-if="expanded[g.key]" v-for="e in g.edges" :key="e.key" class="edge">
   <button :aria-label="pathOf(e.row)" @click="emit('open',e.entries[0])">{{e.row.parent_keyword===center?'→':'←'}} {{g.label}}</button>
   <button v-for="word in e.entries" :key="word.key" :aria-label="pathOf(word.row)" @click="emit('open',word)">{{e.row.parent_keyword===center?word.row.term:e.row.parent_keyword}}</button>
   <template v-if="e.aliases.length&&e.row.parent_keyword===center"><small>同义表达</small><button v-for="alias in e.aliases" :key="alias.key" @click="emit('open',alias)">{{alias.row.term}}</button></template>
   <button class="recenter" @click="emit('center',neighbor(e))">以{{neighbor(e)}}为中心查看</button>
  </div>
 </section></div>
 <p v-if="!branches.length">这个词还没有直接关联的词条。</p>
</section>
</template>
<style scoped>
.map{display:flex;align-items:flex-start;gap:1rem;flex-wrap:wrap;margin:1rem 0}.center,.branch-title{border-radius:8px;padding:.55rem .85rem}.center{background:#16433c;color:white}.branches{flex:1;min-width:190px;border-left:2px solid #adc4bb}.branch{position:relative;padding:0 0 12px 16px}.branch:before{content:'';position:absolute;left:0;top:17px;width:16px;border-top:2px solid #adc4bb}.edge{margin:6px 0 0 12px;display:flex;align-items:center;flex-wrap:wrap;gap:5px}.edge button{padding:4px 8px}.recenter{font-size:12px}
</style>
