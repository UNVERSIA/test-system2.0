import {test,expect} from '@playwright/test'
import {readFileSync,writeFileSync,renameSync,mkdirSync} from 'node:fs'
import path from 'node:path'

// Only a dedicated synthetic export directory may be mutated by this test.
const dir=path.resolve('../work/gateway-e2e')
test.skip(process.env.WATER_GATEWAY_DIR!==dir,'set WATER_GATEWAY_DIR to the absolute work/gateway-e2e directory')
test('网关持续读取、单位换算、异常筛选、冲突和恢复',async({page})=>{
  test.setTimeout(120000)
  const csv=path.join(dir,'latest.csv')
  mkdirSync(dir,{recursive:true})
  const reg=JSON.parse(readFileSync('../data/demo/gateway-register.json','utf8'))
  for(const point of reg.points)if(point.tag!=='LV-01')point.max_age_s=120
  reg.site+=' · '+new Date().toISOString().slice(11,23)
  const before=JSON.stringify(reg)
  writeFileSync(path.join(dir,'register.json'),before)
  expect(JSON.parse(before).synthetic).toBe(true)
  const now=Date.now()-6500
  function publish(i:number,ppm:number){
    const t=new Date(now+i*1000).toISOString()
    writeFileSync(csv+'.tmp',[
      'tag,timestamp,value,unit,quality',
      'AQ-01,'+t+',0.36,mg/L,GOOD',
      'GAS-01,'+t+','+ppm+',ppm,GOOD',
      'DO-01,'+t+',1.2,mg/L,BAD',
      'LV-01,'+new Date(now-60000).toISOString()+',75,%,GOOD',
      'Q-01,'+t+',500,m3/h,GOOD'
    ].join('\n'))
    renameSync(csv+'.tmp',csv)
  }
  publish(0,1800)
  await page.goto('/data-ingestion')
  await page.getByRole('button',{name:/只读网关监测/}).click()
  const d=page.getByRole('dialog',{name:'只读网关监测'})
  await expect(d).toContainText('合成联调数据',{timeout:14000})
  await expect(d).toContainText('12000 m³/d')
  await d.getByRole('button',{name:/集气口甲烷/}).click()
  await expect(d.locator('.instrument h2')).toContainText('0.18 %vol')
  publish(1,1900)
  await expect(d.locator('.instrument h2')).toContainText('0.19 %vol',{timeout:14000})
  await expect(d.locator('circle')).toHaveCount(2)
  await page.screenshot({path:'test-results/virtual-plant/gateway.png'})
  await d.getByLabel('仅需核查').check()
  await expect(d.locator('.inventory button')).toHaveCount(2)
  await expect(d).toContainText('过期')
  await expect(d).toContainText('质量异常')
  publish(1,2000)
  await expect(d).toContainText('本批未接收',{timeout:14000})
  await expect(d.locator('.instrument')).toHaveCount(0)
  publish(2,2100)
  await expect(d.locator('.instrument')).toBeVisible({timeout:14000})
  await expect(d.locator('circle')).toHaveCount(3)
  await d.getByLabel('仅需核查').uncheck()
  for(const [i,ppm] of [[3,2000],[4,1850],[5,2600]]){
    publish(i,ppm)
    await expect(d.locator('circle')).toHaveCount(i+1,{timeout:14000})
  }
  await expect(d.locator('aside')).toContainText('达到复核值')
  await expect(d.locator('aside')).toContainText('本次变化 0.07')
  await page.screenshot({path:'test-results/virtual-plant/gateway-change.png'})
  await page.setViewportSize({width:1440,height:960})
  await d.getByRole('button',{name:'事件记录'}).click()
  await d.getByRole('button',{name:/GAS-01 · 甲烷变化/}).click()
  await expect(d.locator('.evidence .event-sample')).toHaveCount(6)
  await expect(d.locator('.evidence')).toContainText('变化 0.07')
  await expect(d.locator('.instrument h2')).toContainText('0.26')
  const download=page.waitForEvent("download")
  await d.getByRole('button',{name:'导出事件依据'}).click()
  const report=JSON.parse(readFileSync(await (await download).path(),'utf8'))
  expect(report.point.tag).toEqual('GAS-01')
  expect(report.synthetic).toBe(true)
  expect(report.event.evidence.samples).toHaveLength(6)
  expect(report.event.evidence.change.delta).toBeCloseTo(.07)
  await page.screenshot({path:'test-results/virtual-plant/gateway-events.png'})
  await d.getByRole('button',{name:'定位当前测点'}).click()
  const map=d.locator('.gateway-map')
  await expect(map.locator('.vp-unit-label:visible')).toHaveCount(3)
  await expect(map.locator('.vp-unit-label.selected')).toContainText('0.26 %vol')
  await expect(map.locator('.vp-scene-legend')).toHaveCount(0)
  await expect(map.locator('.vp-unit-label.risk-attention:visible')).toHaveCount(3)
  await map.getByRole('button',{name:/好氧池/}).click()
  await expect(d.locator('.instrument')).toContainText('DO-01')
  await d.locator('.group').getByRole('button',{name:/AQ-01/}).click()
  await expect(d.locator('.instrument h2')).toContainText('0.36 mg/L')
  await page.screenshot({path:'test-results/virtual-plant/gateway-map.png'})
  await d.getByRole('button',{name:'聚焦所选'}).click()
  await d.getByRole('button',{name:'全厂'}).click()
  await d.getByRole('button',{name:'关闭监测'}).click()
  await expect(d).toBeHidden()
  await expect(d.locator('canvas')).toHaveCount(0)
  expect(readFileSync(path.join(dir,'register.json'),'utf8')).toEqual(before)
})
