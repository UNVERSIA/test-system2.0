<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
type Item = { name: string; label: string; img: string }
type Level = { id: number; name: string; correct: Item[]; tips: Record<string, string[]> }
const level = ref<Level>({ id: 1, name: '', correct: [], tips: {} })
const levels = ref<any[]>([])
const pool = ref<Item[]>([])
const order = ref<Item[]>([])
const completed = ref<number[]>([])
const score = ref(0)
const progress = ref(0)
const result = ref('')
const success = ref(false)
const busy = ref(false)
const dragged = ref<{ item: Item; from: 'pool' | 'order'; index: number } | null>(null)
const remaining = computed(() => pool.value.filter(item => !order.value.some(entry => entry.name === item.name)))
function image(item: Item) { return `/assets/game/${item.img}` }
function applyState(state: any) {
  level.value = state.level || level.value
  levels.value = state.levels || []
  completed.value = state.completed_levels || []
  score.value = state.score || 0
  progress.value = state.progress || 0
  pool.value = [...(level.value.correct || [])].sort(() => Math.random() - 0.5)
  order.value = []
  result.value = ''
  success.value = false
}
async function load() {
  busy.value = true
  try { applyState((await api.get('/game/state')).data) }
  catch { result.value = '游戏服务连接失败，请检查 FastAPI 服务' }
  finally { busy.value = false }
}
function add(item: Item) {
  if (!order.value.some(entry => entry.name === item.name)) order.value.push(item)
  result.value = ''
}
function drop(targetIndex?: number) {
  if (!dragged.value) return
  const { item, from, index } = dragged.value
  if (from === 'order') order.value.splice(index, 1)
  else if (order.value.some(entry => entry.name === item.name)) return
  if (targetIndex === undefined) order.value.push(item)
  else order.value.splice(targetIndex, 0, item)
  dragged.value = null
  result.value = ''
}
function move(index: number, direction: number) {
  const target = index + direction
  if (target < 0 || target >= order.value.length) return
  const [item] = order.value.splice(index, 1)
  order.value.splice(target, 0, item)
}
async function submit() {
  busy.value = true
  try {
    const response = await api.post('/game/submit', { level: level.value.id - 1, order: order.value.map(item => item.name) })
    result.value = response.data.message
    success.value = response.data.correct
    const state = response.data.state
    completed.value = state.completed_levels
    levels.value = state.levels
    score.value = state.score
    progress.value = state.progress
  } catch (error: any) { result.value = error?.response?.data?.detail || '提交失败'; success.value = false }
  finally { busy.value = false }
}
async function navigate(direction: 'previous' | 'next') {
  busy.value = true
  try { applyState((await api.post(`/game/${direction}`)).data) }
  catch (error: any) { result.value = error?.response?.data?.detail || '关卡切换失败' }
  finally { busy.value = false }
}
async function choose(index: number) {
  try { applyState((await api.post('/game/level', { level: index })).data) }
  catch (error: any) { result.value = error?.response?.data?.detail || '该关卡尚未解锁' }
}
async function restart() {
  if (!window.confirm('确定重新开始全部五关吗？计分和解锁进度将清零。')) return
  applyState((await api.post('/game/reset')).data)
}
onMounted(load)
</script>
<template>
  <section class="page game-workspace">
    <article class="game-original" :style="{ backgroundImage: 'linear-gradient(rgba(255,255,255,.3),rgba(255,255,255,.3)),url(/assets/game/bg.jpg)' }">
      <h2 class="legacy-level-title">{{ level.name }}</h2>
      <div class="game-columns">
        <section class="game-component-pool"><h4>组件库</h4>
          <button v-for="item in remaining" :key="item.name" class="game-component" draggable="true" @dragstart="dragged = { item, from: 'pool', index: 0 }" @click="add(item)">
            <img :src="image(item)" :alt="item.name" /><span>{{ item.label }}</span>
          </button>
        </section>
        <section class="game-order-zone" @dragover.prevent @drop="drop()"><h4>流程区</h4>
          <div v-if="!order.length" class="game-order-empty">将工艺组件拖放到这里，或单击左侧组件添加</div>
          <template v-for="(item, index) in order" :key="item.name">
            <div class="game-order-item" draggable="true" @dragstart="dragged = { item, from: 'order', index }" @dragover.prevent @drop.stop="drop(index)">
              <img :src="image(item)" :alt="item.name" /><span>{{ item.label }}</span>
              <div class="game-order-controls"><button :aria-label="`${item.name}上移`" :disabled="index === 0" @click="move(index, -1)">上移</button><button :aria-label="`${item.name}下移`" :disabled="index === order.length - 1" @click="move(index, 1)">下移</button><button :aria-label="`移除${item.name}`" @click="order.splice(index, 1)">移除</button></div>
            </div>
            <span v-if="index < order.length - 1" class="game-arrow" aria-hidden="true">↓</span>
          </template>
        </section>
      </div>
      <div class="game-actions"><button class="legacy-game-button" :disabled="busy || !order.length" @click="submit">提交</button><button class="legacy-game-button" @click="order = []; result = ''">重置</button><button class="legacy-game-button" :disabled="!order.length" @click="order.pop()">撤销上一步</button><button class="legacy-game-button" :disabled="level.id <= 1" @click="navigate('previous')">上一关</button><button class="legacy-game-button" :disabled="busy || !completed.includes(level.id - 1)" @click="navigate('next')">{{ level.id === 5 ? '重新开始' : '下一关' }}</button><button class="legacy-game-button" @click="restart">重置全部进度</button></div>
      <p v-if="result" class="game-feedback" :class="{ success }" aria-live="polite">{{ result }}</p>
    </article>
    <nav class="level-nav" aria-label="选择关卡">
      <button v-for="(item, index) in levels" :key="item.id" :class="{ current: item.current, complete: item.completed }" :disabled="!item.unlocked" @click="choose(index)">{{ item.completed ? '已通过' : item.current ? '当前关' : item.unlocked ? '已解锁' : '未解锁' }} · 第{{ index + 1 }}关</button>
    </nav>
    <div class="game-summary"><span class="data-badge">总分 {{ score }} · 进度 {{ progress }}%</span><div class="game-progress" aria-label="闯关进度"><i :style="{ width: `${progress}%` }" /></div></div>
    <details class="game-rules"><summary>游戏规则与三级提示</summary><p>从左侧组件库拖拽或单击添加工艺模块，按正确处理顺序排列后提交。可撤销、重置或使用上移／下移按钮调整顺序。完成当前关卡后解锁下一关；连续答错会依次给出功能提示、工艺位置提示和明确答案。五关分别覆盖预处理、生物处理、深度处理、高级处理和污泥处理。</p></details>
  </section>
</template>
