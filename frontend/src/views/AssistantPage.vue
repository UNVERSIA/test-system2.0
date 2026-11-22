<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { api } from '../api'
import WanziPet from '../components/wanzi/WanziPet.vue'
import { useWanziStore } from '../stores/wanzi'

const store = useWanziStore()
const composer = ref('')
const chatList = ref<HTMLElement | null>(null)
const confirmClear = ref(false)
const testStatus = ref('')
const testing = ref(false)
const questions = ['水厂有哪些工艺流程？', '如何优化工艺降低排放？', '有哪些减排技术？', '甲烷排放是如何计算的？', 'LSTM预测如何使用？']

async function send(text = composer.value) {
  if (store.sending || !text.trim()) return
  composer.value = ''
  await store.sendMessage(text)
  await nextTick()
  chatList.value?.scrollTo({ top: chatList.value.scrollHeight, behavior: 'smooth' })
}
async function clear() {
  await store.clearHistory()
  confirmClear.value = false
}
async function testConnection() {
  testing.value = true
  testStatus.value = '正在测试 Coze 连接…'
  try {
    const response = await api.post('/chat/test')
    testStatus.value = response.data.message
  } catch (error: any) {
    testStatus.value = error?.response?.data?.detail || '连接测试失败，请检查 FastAPI 服务'
  } finally {
    testing.value = false
  }
}
function exportHistory() {
  const content = JSON.stringify({ assistant: '烷仔', exportedAt: new Date().toISOString(), messages: store.messages }, null, 2)
  const url = URL.createObjectURL(new Blob([content], { type: 'application/json;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `烷仔对话-${new Date().toISOString().slice(0, 10)}.json`
  anchor.click()
  URL.revokeObjectURL(url)
}
watch(() => store.messages.length, async () => {
  await nextTick()
  if (chatList.value) chatList.value.scrollTop = chatList.value.scrollHeight
})
</script>

<template>
  <section class="page assistant-workspace">
    <header class="parity-heading">
      <div><span class="section-kicker">数字孪生 · 智能交互</span><h2>污水处理智能助手</h2></div>
      <span class="data-badge">本地 3D 模型 · Coze 真实接口</span>
    </header>
    <div class="assistant-layout">
      <article class="assistant-character panel">
        <div class="assistant-model" data-testid="assistant-wanzi-model">
          <WanziPet />
        </div>
        <div class="assistant-identity"><strong>烷仔</strong><span>污水处理数字人助手</span></div>
        <p>{{ store.greeting }}</p>
        <small>拖动模型可旋转，单击模型可播放招呼动作。</small>
      </article>
      <article class="assistant-dialog panel">
        <div class="assistant-dialog-heading"><div><h3>与烷仔对话</h3><p>回答由 Coze 智能体提供；未配置时会明确提示。</p></div><span class="online-dot" /></div>
        <div class="quick-questions" aria-label="快捷问题">
          <button v-for="question in questions" :key="question" :disabled="store.sending" @click="send(question)">{{ question }}</button>
        </div>
        <div ref="chatList" class="assistant-messages" aria-live="polite">
          <div v-if="!store.messages.length" class="assistant-empty"><strong>欢迎来到这里</strong><p>你可以询问污水处理工艺、甲烷核算、减排优化或网站使用方法。</p></div>
          <div v-for="(message, index) in store.messages" :key="`${message.timestamp}-${index}`" class="assistant-message" :class="message.role">
            <span>{{ message.role === 'user' ? '我' : '烷仔' }}</span><p>{{ message.content }}</p>
          </div>
          <p v-if="store.sending" class="assistant-thinking">烷仔正在思考……</p>
        </div>
        <form class="assistant-composer" @submit.prevent="send()">
          <input v-model="composer" aria-label="数字人问题" maxlength="1000" :disabled="store.sending" placeholder="输入你的污水处理问题…" />
          <button type="submit" :disabled="store.sending || !composer.trim()">{{ store.sending ? '发送中' : '发送' }}</button>
        </form>
      </article>
      <aside class="assistant-tools panel">
        <h3>助手设置</h3>
        <button @click="testConnection" :disabled="testing">{{ testing ? '测试中…' : '测试 Coze 连接' }}</button>
        <button @click="exportHistory" :disabled="!store.messages.length">导出历史对话（JSON）</button>
        <button class="danger-outline" @click="confirmClear = true" :disabled="!store.messages.length">清空当前对话</button>
        <p v-if="testStatus" class="tool-status">{{ testStatus }}</p>
        <div class="assistant-privacy"><strong>连接说明</strong><p>模型和图片均从本地加载。对话内容只保存在当前浏览器与原后端会话中，不会伪造智能体回答。</p></div>
      </aside>
    </div>
    <div v-if="confirmClear" class="modal-backdrop" @click.self="confirmClear = false">
      <div class="confirm-dialog" role="dialog" aria-modal="true" aria-label="确认清空对话" @keydown.esc="confirmClear = false">
        <h3>清空当前对话？</h3><p>此操作会删除浏览器和原后端中的当前历史，且无法撤销。</p>
        <div><button @click="confirmClear = false">取消</button><button class="danger-button" @click="clear">确认清空</button></div>
      </div>
    </div>
  </section>
</template>
