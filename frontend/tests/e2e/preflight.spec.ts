import {test,expect} from '@playwright/test'
import {readFileSync} from 'node:fs'

test('接入预检逐行列出异常，更换快照后重新核对并导出',async({page})=>{
  await page.setViewportSize({width:1440,height:900})
  await page.goto('/data-ingestion')
  await page.getByRole('button',{name:'接入预检'}).click()
  const d=page.getByRole('dialog',{name:'接入预检'})
  const stamp=new Date(Date.now()-3000).toISOString()
  const valid=['tag,timestamp,value,unit,quality','GAS-01,'+stamp+',2000,ppm,GOOD',
    'QG-01,'+stamp+',1000,m3/h,GOOD','TG-01,'+stamp+',20,°C,GOOD','PG-01,'+stamp+',101325,Pa,GOOD']
  await d.getByLabel(/测点台账/).setInputFiles('../data/demo/gateway-outlet.json')
  const upload=async(rows:string[])=>{
    await d.getByLabel(/采集快照/).setInputFiles({name:'latest.csv',mimeType:'text/csv',buffer:Buffer.from(rows.join('\n'))})
    await expect(d.getByText('导出检查报告')).toHaveCount(0)
    await d.getByText('开始预检').click()
  }
  await upload(valid.slice(0,4).map(s=>s.replace('ppm','%').replace('°C,GOOD','°C,BAD')))
  await expect(d).toContainText('1 / 4')
  await expect(d).toContainText('单位与登记不符')
  await expect(d).toContainText('质量码不是 GOOD')
  await expect(d).toContainText('快照缺少该位号')
  await page.screenshot({path:'../work/preflight.png'})
  await upload(valid)
  await expect(d).toContainText('4 / 4')
  await expect(d).toContainText('1 / 1')
  const download=page.waitForEvent('download')
  await d.getByText('导出检查报告').click()
  const report=JSON.parse(readFileSync(await (await download).path(),'utf8'))
  expect(report).toMatchObject({schema:'gateway-readiness-v1',synthetic:true,readable:true,usable:4,issue_count:0})
  expect(report.points[0]).not.toHaveProperty('value')
  await upload([...valid,valid[1]])
  await expect(d).toContainText('整批阻断')
  await expect(d).toContainText('0 / 4')
  await expect(d).toContainText('CSV 第 6 行')
})
