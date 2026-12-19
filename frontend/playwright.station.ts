import {defineConfig} from '@playwright/test'
import config from './playwright.config'
const installed=process.env.STATION_INSTALL_DIR
const origin=installed?'http://127.0.0.1:8000':'http://127.0.0.1:5174'
export default defineConfig({...config,
  use:{...config.use,baseURL:origin,trace:'off'},
  outputDir:'../work/station-results',
  webServer:{cwd:installed,command:installed?'python -I -B station.py serve':'python -m uvicorn app.station:app --app-dir ../backend --host 127.0.0.1 --port 5174 --workers 1',
    url:origin+'/api/access/status',reuseExistingServer:false,timeout:120000}
})
