<script setup>
defineProps({label:{type:String,default:'示例数据'}})
</script>
<template><span class="preview-badge" aria-label="数据来源">{{label}}</span></template>
