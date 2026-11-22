import { expect, test } from '@playwright/test'

const routes = ['3d', 'process', 'data-ingestion', 'footprint', 'account', 'optimization', 'prediction', 'technology', 'factors', 'assistant', 'game']

test('全部路由在两种桌面尺寸真实渲染且无横向溢出', async ({ page, request }) => {
  test.setTimeout(180000)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
  page.on('response', response => { if (response.status() === 404) errors.push(`404 ${response.url()}`) })
  await request.post('/api/virtual-plant/reset')
  await request.post('/api/game/reset')
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto('/footprint')
  await page.getByRole('button', { name: '执行三阶段甲烷核算' }).click()
  await expect(page.locator('.status')).toContainText('三阶段核算完成', { timeout: 90000 })
  await page.goto('/account')
  await page.getByRole('button', { name: '更新账户核算' }).click()
  await expect(page.locator('.status')).toContainText('三阶段核算完成')
  await page.goto('/optimization')
  await page.getByRole('button', { name: '运行完整优化分析' }).click()
  await expect(page.locator('.status')).toContainText('分析完成', { timeout: 90000 })
  await page.goto('/prediction')
  await page.locator('select').selectOption('1')
  await page.getByRole('button', { name: '进行预测' }).click()
  await expect(page.locator('.status')).toContainText('预测完成')
  await page.goto('/technology')
  await page.getByRole('button', { name: '运行技术对比分析' }).click()
  await expect(page.locator('.status')).toContainText('分析完成')
  for (const width of [1366, 1920]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 })
    for (const route of routes) {
      await page.locator('.nav-item').nth(routes.indexOf(route)).click()
      await expect(page).toHaveURL(new RegExp(`/${route}$`))
      if (route === '3d') await expect(page.locator('canvas[aria-label="虚拟水厂三维场景"]')).toHaveClass(/ready/)
      if (route === 'footprint' && await page.locator('.heat-cell').count() === 0) { await page.getByRole('button', { name: '执行三阶段甲烷核算' }).click(); await expect(page.locator('.status')).toContainText('三阶段核算完成', { timeout: 90000 }) }
      if (route === 'footprint') await expect(page.locator('.heat-cell')).toHaveCount(6)
      if (route === 'account' && await page.locator('.kpi-grid.four > div').count() === 0) { await page.getByRole('button', { name: '更新账户核算' }).click(); await expect(page.locator('.status')).toContainText('三阶段核算完成') }
      if (route === 'account') await expect(page.locator('.kpi-grid.four > div')).toHaveCount(8)
      if (route === 'optimization' && await page.locator('.data-table tbody tr').count() === 0) { await page.getByRole('button', { name: '运行完整优化分析' }).click(); await expect(page.locator('.status')).toContainText('分析完成', { timeout: 90000 }) }
      if (route === 'optimization') await expect(page.locator('.data-table tbody tr')).toHaveCount(4)
      if (route === 'prediction' && await page.locator('.prediction-table tbody tr').count() === 0) { await page.locator('select').selectOption('1'); await page.getByRole('button', { name: '进行预测' }).click(); await expect(page.locator('.status')).toContainText('预测完成') }
      if (route === 'prediction') await expect(page.locator('.prediction-table tbody tr')).toHaveCount(30)
      if (route === 'technology' && await page.locator('.data-table tbody tr').count() === 0) { await page.getByRole('button', { name: '运行技术对比分析' }).click(); await expect(page.locator('.status')).toContainText('分析完成') }
      if (route === 'technology') await expect(page.locator('.data-table tbody tr')).toHaveCount(3)
      if (route === 'assistant') await expect(page.getByTestId('assistant-wanzi-model').locator('.wanzi-pet-container')).toHaveAttribute('data-model-loaded', 'true', { timeout: 30000 })
      if (route === 'factors') await expect(page.locator('.status')).toContainText('已加载')
      await expect(page.locator('.main-sidebar')).toBeVisible()
      const dimensions = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, viewport: window.innerWidth }))
      expect(dimensions.scroll, `${route} 在 ${width} 下横向溢出`).toBeLessThanOrEqual(dimensions.viewport)
      await page.screenshot({ path: `test-results/visual/${route}-${width}.png`, fullPage: true })
    }
  }
  expect(errors).toEqual([])
})
