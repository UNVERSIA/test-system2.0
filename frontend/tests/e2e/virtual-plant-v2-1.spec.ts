import { expect, test } from '@playwright/test'
import path from 'node:path'

const backend = '/api/virtual-plant'
const ingestion = `${backend}/ingestion`
const demoFile = path.resolve('../data/demo/deidentified_runtime_demo.csv')
const screenshots = path.resolve('test-results/virtual-plant')
let importId = ''

test.beforeEach(async ({ request }) => {
  importId = ''
  await request.post(`${ingestion}/replay/close`)
  await request.post(`${backend}/reset`)
})

test.afterEach(async ({ request }) => {
  if (importId) await request.delete(`${ingestion}/imports/${importId}`)
  await request.post(`${ingestion}/replay/close`)
  await request.post(`${backend}/reset`)
})

test('脱敏样例完成十步接入、质量审计、统一回放、缺失显示和DEMO切换', async ({ page, request }) => {
  const errors: string[] = []
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
  page.on('pageerror', error => errors.push(error.message))
  page.on('response', response => { if (response.status() === 404) errors.push(`404 ${response.url()}`) })

  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto('/data-ingestion')
  await expect(page.getByTestId('data-ingestion-workbench')).toBeVisible()
  await expect(page.getByText('NO_REAL_DATA_AVAILABLE').first()).toBeVisible()
  await page.screenshot({ path: path.join(screenshots, 'data-ingestion-1366.png'), fullPage: true })

  await page.getByTestId('ingest-file-input').setInputFiles(demoFile)
  const uploadResponse = page.waitForResponse(response => response.url().endsWith('/ingestion/upload') && response.request().method() === 'POST')
  await page.getByTestId('upload-button').click()
  const uploaded = await (await uploadResponse).json()
  importId = uploaded.import_id
  await expect(page.getByRole('heading', { name: '识别文件结构' })).toBeVisible()
  await expect(page.locator('.ingestion-table-wrap tbody tr').first()).toContainText('2025-01-01 08:00:00')

  await page.getByTestId('detect-button').click()
  await expect(page.getByRole('heading', { name: '选择水厂配置' })).toBeVisible()
  await page.getByLabel('归档厂站').fill('北区测试厂')
  await page.getByRole('button', { name: '确认配置并检查映射' }).click()
  await expect(page.getByTestId('mapping-table')).toBeVisible()
  await expect(page.getByTestId('mapping-table')).toContainText('好氧池.DO(mg/L)')
  await expect(page.getByTestId('mapping-table')).toContainText('厌氧池.甲烷(mg/L)')
  await page.getByRole('button', { name: '确认字段映射' }).click()
  await page.getByRole('button', { name: '保存映射并生成转换预览' }).click()
  await expect(page.getByRole('heading', { name: '时间戳与时区确认' })).toBeVisible()

  await page.locator('.ingestion-steps button').nth(3).click()
  await page.getByTestId('reusable-mapping-select').selectOption('deidentified-default-v2-1')
  await page.getByTestId('reuse-mapping').click()
  await expect(page.locator('.ingestion-notice')).toContainText('已载入映射 deidentified-default-v2-1')
  await expect(page.getByTestId('mapping-table')).toContainText('好氧池.DO(mg/L)')
  await page.getByRole('button', { name: '确认字段映射' }).click()
  await page.getByRole('button', { name: '保存映射并生成转换预览' }).click()
  await expect(page.getByRole('heading', { name: '时间戳与时区确认' })).toBeVisible()

  await page.getByTestId('audit-button').click()
  await expect(page.getByTestId('quality-report')).toBeVisible()
  await expect(page.getByTestId('quality-grade')).toHaveText('B')
  await expect(page.locator('.methane-gate')).toContainText('甲烷质量排放计算：禁止')
  await expect(page.getByTestId('missing-fields')).not.toHaveText('0')
  await page.screenshot({ path: path.join(screenshots, 'quality-report-1366.png'), fullPage: true })

  await page.getByRole('button', { name: '查看问题与隔离记录' }).click()
  await expect(page.getByTestId('issue-list')).toContainText('MISSING_VALUE')
  await page.getByRole('button', { name: '已查看问题，进入标准化确认' }).click()
  await page.getByTestId('standardize-button').click()
  await expect(page.getByTestId('enter-replay')).toBeVisible()
  await expect(page.locator('.ingestion-stage')).toContainText('90 条标准化记录')

  await page.setViewportSize({ width: 1920, height: 1080 })
  await page.getByTestId('enter-replay').click()
  await expect(page).toHaveURL(/\/3d$/)
  await expect(page.getByTestId('current-data-mode')).toHaveText('UPLOADED')
  await expect(page.getByTestId('replay-timeline')).toHaveValue('0')
  await expect(page.locator('.vp-unit-label')).toHaveCount(16)
  await expect(page.locator('canvas[aria-label="虚拟水厂三维场景"]')).toHaveCount(1)
  await expect(page.locator('.vp-equipment-editor')).toHaveCount(0)

  await page.getByRole('button', { name: '单步', exact: true }).click()
  await expect(page.getByTestId('replay-timeline')).toHaveValue('1')
  let state = await (await request.get(`${backend}/state`)).json()
  expect(state.replay.index).toBe(1)
  expect(state.total_inflow_m3_d).toBe(12050)
  await expect(page.locator('.vp-kpis')).toContainText('12050')
  const expectedClock = new Date(state.timestamp).toLocaleString('zh-CN', { hour12: false })
  await expect(page.getByTestId('plant-clock')).toHaveText(expectedClock)

  await page.getByRole('button', { name: '厌氧池', exact: true }).click()
  await page.getByTestId('replay-timeline').evaluate((element: HTMLInputElement) => {
    element.value = '6'
    element.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await expect(page.getByTestId('replay-timeline')).toHaveValue('6')
  await expect(page.locator('.vp-detail-panel')).toContainText('4.20 mg/L')
  await expect(page.locator('.vp-unit-label', { hasText: '厌氧池' })).toHaveClass(/risk-critical/)
  await expect(page.getByTestId('state-trend')).toContainText('4.20')
  state = await (await request.get(`${backend}/state`)).json()
  const anaerobic = state.units.find((unit: { unit_id: string }) => unit.unit_id === 'anaerobic_tank')
  const layer = page.getByLabel('三维测点图层')
  await layer.selectOption('methane')
  const tag = page.locator('.vp-unit-label', { hasText: '厌氧池' })
  await expect(tag).toContainText('4.2 mg/L')
  await layer.selectOption('ch4_concentration')
  await expect(tag).not.toContainText('mg/L')
  await expect(page.locator('.vp-plant-summary')).toHaveCount(0)
  await layer.selectOption('name')
  expect(anaerobic.methane_mg_l).toBe(4.2)
  expect(state.alarms.some((alarm: { id: string }) => alarm.id === 'methane:anaerobic_tank')).toBe(true)
  await page.getByRole('button', { name: /告警与事件/ }).click()
  await expect(page.locator('.vp-alarm-log')).toContainText('甲烷上传记录为4.20 mg/L')
  await page.screenshot({ path: path.join(screenshots, 'uploaded-replay-1920.png'), fullPage: true })

  await page.getByRole('button', { name: '好氧池', exact: true }).click()
  await page.getByRole('button', { name: '状态趋势', exact: true }).click()
  await page.getByTestId('replay-timeline').evaluate((element: HTMLInputElement) => {
    element.value = '4'
    element.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await expect(page.getByTestId('quality-DO')).toContainText('无记录')
  await expect(page.getByTestId('trend-do')).toContainText('无记录')
  await page.getByRole('button', { name: '粗格栅', exact: true }).click()
  await expect(page.getByTestId('quality-COD')).toContainText('无测点')
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.screenshot({ path: path.join(screenshots, 'uploaded-missing-1366.png'), fullPage: true })
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)

  await page.getByRole('button', { name: '切回 DEMO' }).click()
  await expect(page.getByTestId('current-data-mode')).toHaveText('DEMO')
  await expect(page.getByRole('combobox', { name: '示范场景' })).toBeVisible()
  await page.goto('/data-ingestion')
  await page.getByLabel('筛选厂站').selectOption('北区测试厂')
  await page.getByLabel('查找历史批次').fill(importId.slice(0, 8))
  await expect(page.locator('.archive article')).toHaveCount(1)
  await page.screenshot({ path: path.join(screenshots, 'archive-1366.png'), fullPage: true })
  await page.getByRole('button', { name: '继续回放' }).click()
  await expect(page.getByTestId('replay-timeline')).toHaveValue('4')
  await expect(page.locator('.vp-replay-notice')).toContainText('北区测试厂 · 进度已保存')
  await expect(page.locator('canvas[aria-label="虚拟水厂三维场景"]')).toHaveCount(1)
  expect(errors).toEqual([])
})

test('同出口同步干气试算与跨时刻失效', async ({ page, request }) => {
  const upload = await request.post(ingestion + '/upload', { multipart: {
    file: { name: 'deidentified_gas_outlet_demo.csv', mimeType: 'text/csv',
      buffer: Buffer.from(await (await import('node:fs/promises')).readFile(path.resolve('../data/demo/deidentified_gas_outlet_demo.csv'))) }
  } })
  expect(upload.ok()).toBeTruthy()
  importId = (await upload.json()).import_id
  async function post(action: string, extra = {}) {
    const res = await request.post(ingestion + '/' + action, { data: { import_id: importId, ...extra } })
    expect(res.ok(), await res.text()).toBeTruthy()
    return res.json()
  }
  const fields = await post('detect')
  await post('mapping', { timestamp_column: fields.timestamp_column, mappings: fields.mappings, timezone: 'Asia/Shanghai' })
  await post('audit')
  await post('standardize')
  await post('replay/sessions')
  await page.goto('/3d')
  await page.locator('.vp-unit-label').filter({ hasText: '除臭' }).first().click()
  await page.getByLabel('三维测点图层').selectOption('ch4_concentration')
  await page.getByRole('button', { name:'核对同步数据' }).click()
  const compute = page.getByRole('button', { name:'试算甲烷流率' })
  await expect(compute).toBeDisabled()
  await page.locator('.gas-check input').check()
  await compute.click()
  await expect(page.locator('.gas-check output')).toContainText('0.715')
  await page.getByRole('button', { name: '单步', exact: true }).click()
  await expect(page.locator('.gas-check output')).toHaveCount(0)
  await page.getByRole('button', { name:'核对同步数据' }).click()
  await expect(page.locator('.gas-check')).toContainText('工况气量无同步记录')
})
