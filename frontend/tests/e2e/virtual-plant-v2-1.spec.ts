import { expect, test } from '@playwright/test'
import path from 'node:path'

const backend = 'http://127.0.0.1:8000/api/virtual-plant'
const ingestion = `${backend}/ingestion`
const demoFile = path.resolve('../data/demo/deidentified_runtime_demo.csv')
const screenshots = path.resolve('../docs/virtual_plant_v2_1/screenshots')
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
  await expect(page.locator('canvas[aria-label="虚拟水厂三维场景"]')).toHaveCount(1)
  expect(errors).toEqual([])
})
