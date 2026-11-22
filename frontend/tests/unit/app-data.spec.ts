import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAppDataStore } from '../../src/stores/appData'

describe('运行数据月份隔离', () => {
  beforeEach(() => setActivePinia(createPinia()))
  it('保留全量记录并仅筛选所选月份', () => {
    const store = useAppDataStore()
    store.setData([
      { 日期: '2025-01-01', value: 1 },
      { 日期: '2025-02-01', value: 2 },
      { 日期: '2025-02-15', value: 3 },
    ], '单元测试')
    store.calculated = [{ total_CO2eq: 10 }]
    expect(store.availableMonths).toEqual(['2025-01', '2025-02'])
    store.selectMonth('2025-02')
    expect(store.records).toHaveLength(2)
    expect(store.allRecords).toHaveLength(3)
    expect(store.calculated).toEqual([])
    store.selectMonth('全部数据')
    expect(store.records).toHaveLength(3)
  })
})
