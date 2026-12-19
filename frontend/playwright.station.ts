import {defineConfig} from '@playwright/test'
import config from './playwright.config'
export default defineConfig({...config,
  use:{...config.use,baseURL:'http://127.0.0.1:5174',trace:'off'},
  outputDir:'../work/station-results',
  webServer:{command:'npm run dev -- --host 127.0.0.1 --port 5174 --strictPort',
    url:'http://127.0.0.1:5174/api/access/status',reuseExistingServer:false,timeout:120000}
})
