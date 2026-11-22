import { ref, watch } from 'vue'
import { defineStore } from 'pinia'
import { useAppDataStore } from './appData'
import { useVirtualPlantStore } from './virtualPlant'

export const useSettingsStore = defineStore('settings', () => {
  const aerationAdjust = ref(0)
  const pacAdjust = ref(0)
  const sludgeRatio = ref(0.5)
  const flowEnabled = ref(true)
  const flowSpeed = ref(10000)
  const status = ref('')
  const appData = useAppDataStore()
  const plant = useVirtualPlantStore()

  watch(flowEnabled, value => { plant.animationEnabled = value })
  watch(flowSpeed, value => { plant.waterFlowSpeed = value })

  function applyProcessAdjustments() {
    if (!appData.records.length) {
      status.value = '请先生成模拟数据或上传 Excel，再应用工艺调整'
      return
    }
    const adjusted = appData.records.map(record => ({
      ...record,
      '电耗(kWh)': Number(record['电耗(kWh)'] || 0) * (1 + aerationAdjust.value / 100),
      'PAC投加量(kg)': Number(record['PAC投加量(kg)'] || 0) * (1 + pacAdjust.value / 100),
      '污泥回流比': sludgeRatio.value,
    }))
    appData.setData(adjusted, `工艺情景：曝气 ${aerationAdjust.value}%，PAC ${pacAdjust.value}%，回流比 ${sludgeRatio.value}`)
    status.value = '工艺情景已应用，可前往核算、账户或优化页面查看结果'
  }

  return { aerationAdjust, pacAdjust, sludgeRatio, flowEnabled, flowSpeed, status, applyProcessAdjustments }
})
