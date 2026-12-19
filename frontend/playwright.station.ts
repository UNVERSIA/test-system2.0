import {defineConfig} from '@playwright/test'
import config from './playwright.config'
export default defineConfig({...config,
  use:{...config.use,baseURL:'http://127.0.0.1:5174',trace:'off'},
  outputDir:'../work/station-results',
  webServer:{command:'python -m uvicorn app.station:app --app-dir ../backend --host 127.0.0.1 --port 5174 --workers 1',
    url:'http://127.0.0.1:5174/api/access/status',reuseExistingServer:false,timeout:120000}
})
