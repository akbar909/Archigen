// Capture the real ArchiGen React components and the generated Blender GLB.
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { spawn } from 'node:child_process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createRequire } from 'node:module'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const out = path.join(root, 'images')
const frontend = path.join(root, 'frontend')
process.chdir(frontend)
const require = createRequire(path.join(frontend, 'package.json'))
const { createServer } = await import(pathToFileURL(path.join(frontend,'node_modules/vite/dist/node/index.js')).href)
const react = (await import(pathToFileURL(require.resolve('@vitejs/plugin-react')).href)).default
const stage = process.argv[2] || 'plans'
const wait = ms => new Promise(r => setTimeout(r, ms))
const html = '<!doctype html><html><head><meta charset="utf-8"><title>ArchiGen thesis evidence</title></head><body><div id="root"></div><script type="module" src="/thesis-capture.jsx"></script></body></html>'
const readJson = file => JSON.parse(fs.readFileSync(path.join(out, file), 'utf8'))
const writeJson = (file, data) => fs.writeFileSync(path.join(out, file), JSON.stringify(data, null, 2) + '\n')
fs.mkdirSync(path.join(out, 'captures'), { recursive: true })
const captures = []
const plugin = {
  name: 'archigen-thesis-capture', enforce: 'pre',
  resolveId(id) {
    if (id === '/thesis-capture.jsx') return path.join(out, '_tools/capture-view.jsx')
    if (id === '/thesis-probe.jsx') return path.join(out, '_tools/capture-probe.jsx')
  },
  transform(code, id) {
    const name = id.replaceAll('\\', '/')
    if (name.endsWith('/src/index.css')) return code.replace(/^@import url\('https:\/\/fonts\.googleapis[^\r\n]+\r?\n/m, '')
    if (!name.endsWith('/components/viewer3d/ViewerStage.jsx')) return null
    return `import EvidenceProbe from '/thesis-probe.jsx';\n${code}`
      .replace("<Environment preset={isNightMode ? 'night' : 'city'} />", '<ambientLight intensity={0.5} />')
      .replace('<SelectionClickGuard isTransforming={isTransforming} />', '<><SelectionClickGuard isTransforming={isTransforming} /><EvidenceProbe state={state} /></>')
  },
  configureServer(server) {
    server.middlewares.use((req, res, next) => {
      if (req.url.split('?')[0] === '/thesis-capture.html') {
        res.setHeader('Content-Type','text/html'); res.end(html); return
      }
      if (req.url.startsWith('/api/')) {
        res.setHeader('Content-Type','application/json'); res.end(JSON.stringify({ assets: [], success: true })); return
      }
      if (!req.url.startsWith('/evidence/')) return next()
      const file = path.resolve(out, decodeURIComponent(req.url.slice('/evidence/'.length).split('?')[0]))
      if (!file.startsWith(out + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
        res.statusCode = 404; res.end('Not found'); return
      }
      const type = { '.glb':'model/gltf-binary', '.json':'application/json', '.png':'image/png', '.html':'text/html', '.txt':'text/plain', '.log':'text/plain' }[path.extname(file)] || 'application/octet-stream'
      res.setHeader('Content-Type', type); res.setHeader('Cache-Control','no-store')
      fs.createReadStream(file).pipe(res)
    })
  },
}
const server = await createServer({ root: frontend, configFile:false, plugins:[plugin, react()],
  server:{host:'127.0.0.1',port:5194,strictPort:true,hmr:false,fs:{allow:[root]}},
  optimizeDeps:{ include:['react','react-dom/client','three','@react-three/fiber','@react-three/drei'] } })
let browser, socket
const browserErrors = [], consoleWarnings = []
try {
  await server.listen()
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'archigen-thesis-browser-'))
  const executable = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(p => fs.existsSync(p))
  const flags = ['--headless=new','--remote-debugging-port=0',`--user-data-dir=${profile}`,'--no-first-run','--no-default-browser-check',
    '--disable-background-timer-throttling','--disable-renderer-backgrounding','--window-size=1600,1100','about:blank']
  if (process.env.ARCHIGEN_SOFTWARE_GL === '1') flags.unshift('--use-angle=swiftshader','--enable-unsafe-swiftshader')
  browser = spawn(executable, flags, {windowsHide:true,stdio:'ignore'})
  const portFile = path.join(profile,'DevToolsActivePort')
  for(let i=0;i<200&&!fs.existsSync(portFile);i++) await wait(100)
  if(!fs.existsSync(portFile)) throw new Error(`Browser did not start: ${executable}`)
  const [port, endpoint] = fs.readFileSync(portFile,'utf8').trim().split(/\r?\n/)
  socket = new WebSocket(`ws://127.0.0.1:${port}${endpoint}`)
  await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject})
  let seq=0
  const pending=new Map()
  socket.onmessage=({data})=>{
    const r=JSON.parse(data)
    if(r.method==='Runtime.exceptionThrown') browserErrors.push(r.params.exceptionDetails.exception?.description || r.params.exceptionDetails.text)
    if(r.method==='Runtime.consoleAPICalled' && ['error','warning'].includes(r.params.type)) consoleWarnings.push(r.params.args.map(x=>x.description||x.value).join(' '))
    if(pending.has(r.id)){const {resolve,reject,timer}=pending.get(r.id);pending.delete(r.id);clearTimeout(timer);r.error?reject(r.error):resolve(r.result)}
  }
  const send=(method,params={},sessionId)=>new Promise((resolve,reject)=>{
    const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(new Error(`CDP timed out: ${method}`))},120000)
    pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})}))
  })
  const {targetId}=await send('Target.createTarget',{url:'about:blank'})
  const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true})
  const evaluate=async expression=>{
    const result=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true},sessionId)
    if(result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description||result.exceptionDetails.text)
    return result.result.value
  }
  const until=async(expression,seconds=45)=>{
    const started=Date.now()
    while(Date.now()-started<seconds*1000){if(await evaluate(`Boolean(${expression})`))return;await wait(150)}
    throw new Error(`Timed out: ${expression}; ${JSON.stringify(await evaluate('document.body.innerText.slice(0,2500)'))}; ${browserErrors.slice(-3).join('\n')}`)
  }
  await send('Runtime.enable',{},sessionId)
  await send('Page.enable',{},sessionId)
  const metrics=async(width=1600,height=1100)=>send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false},sessionId)
  const navigate=async(params,width=1600,height=1100)=>{
    await metrics(width,height)
    await send('Page.navigate',{url:`http://127.0.0.1:5194/thesis-capture.html?${new URLSearchParams(params)}`},sessionId)
    await until('window.evidenceReady')
    if(params.kind!=='model') await wait(500)
  }
  const screenshot=async(file)=>{
    await evaluate('document.fonts.ready')
    const png=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false},sessionId)
    fs.writeFileSync(path.join(out,file),Buffer.from(png.data,'base64'))
    captures.push(file);console.log(`Captured ${file}`)
  }
  const diagnostics=async()=>{
    await evaluate(`document.querySelector('.cad-validation > button')?.click()`)
    await wait(150)
  }
  const collage=async(file,title,panels,width=2500,height=1060)=>{
    const markup=`<!doctype html><html><head><meta charset="utf-8"><style>*{box-sizing:border-box}body{margin:0;background:#edf1f5;color:#142235;font-family:Arial,sans-serif}header{height:88px;padding:22px 30px;font-size:26px;font-weight:bold}main{height:calc(100vh - 125px);display:grid;grid-template-columns:repeat(${panels.length},1fr);gap:20px;padding:0 26px}section{background:white;border:1px solid #a8b5c5;border-radius:9px;overflow:hidden;display:flex;flex-direction:column}h2{font-size:19px;line-height:1.45;margin:0;padding:14px 18px;border-bottom:1px solid #d5dce5;background:#f8fafc}img{width:100%;flex:1;min-height:0;object-fit:contain;background:#10151e}footer{padding:12px 28px;font-size:12px;color:#526378}</style></head><body><header>${title}</header><main>${panels.map(p=>`<section><h2>${p.title}</h2><img src="/evidence/${p.file}"></section>`).join('')}</main><footer>ArchiGen · actual generated geometry and application views · full-resolution source captures and JSON included</footer></body></html>`
    const relative=`captures/${path.basename(file,'.png')}_layout.html`
    fs.writeFileSync(path.join(out,relative),markup)
    await metrics(width,height)
    await send('Page.navigate',{url:`http://127.0.0.1:5194/evidence/${relative}`},sessionId)
    await until('Array.from(document.images).every(i=>i.complete && i.naturalWidth>0)')
    await evaluate('document.documentElement.style.overflow="hidden";document.body.style.overflow="hidden"')
    await screenshot(file)
  }

  if(stage==='plans') {
    await navigate({kind:'prompt',test:'test_1_single_storey'},1900,1180)
    await screenshot('5_1_Prompt_vs_Plan.png')
    await navigate({kind:'plan',test:'test_1_single_storey'})
    await screenshot('A2_Single_Storey_Plan.png')
    for(const floor of [0,1]){
      await navigate({kind:'plan',test:'test_2_two_storey',floor})
      await screenshot(floor===0?'A3_Two_Storey_Ground.png':'A4_Two_Storey_First.png')
    }
    for(const floor of [0,1]){
      await navigate({kind:'plan',test:'test_3_compact_north',floor})
      await screenshot(`captures/test_3_compact_${floor===0?'ground':'first'}.png`)
    }
    await collage('5_2_Compact_Plot.png','Compact 25 × 40 ft north-facing plot — generated two-storey plan',[
      {title:'(a) Ground floor — north-facing entrance',file:'captures/test_3_compact_ground.png'},
      {title:'(b) First floor — aligned staircase opening',file:'captures/test_3_compact_first.png'}])
    const reports={}
    for(const kind of ['before','after']){
      await navigate({kind,test:'test_3_compact_north'},1600,1100)
      reports[kind]=await evaluate('window.evidenceDiagnostics()')
      await diagnostics()
      await screenshot(`captures/validation_${kind}.png`)
    }
    writeJson('validation/client_diagnostics.json',reports)
    await collage('5_3_Validation_Before_After.png','Validation and repair — controlled overlapping-window conflict',[
      {title:'(a) Before — duplicate window at the same location',file:'captures/validation_before.png'},
      {title:'(b) After — validator separates the openings',file:'captures/validation_after.png'}])
    await navigate({kind:'json',test:'test_1_single_storey'},1600,1100)
    await screenshot('A10_Generated_JSON.png')
    await navigate({kind:'terminal',test:'test_1_single_storey'},1600,1040)
    await screenshot('A11_Test_Suite_Output.png')
  } else if(stage==='models') {
    const timings=[]
    let renderer
    for(let run=1;run<=3;run++){
      // Clear browser IndexedDB so the app cannot silently reuse its GLB cache.
      await send('Storage.clearDataForOrigin',{origin:'http://127.0.0.1:5194',storageTypes:'indexeddb,cache_storage'},sessionId)
      await send('Network.clearBrowserCache',{},sessionId)
      const start=performance.now()
      await navigate({kind:'model',test:'test_2_two_storey'},1700,1100)
      await until('window.evidence3d?.ready && document.querySelector(".viewer-container")?.getAttribute("aria-busy")==="false"',100)
      timings.push({stage:'glb_load',test_id:'test_2_two_storey',run,seconds:(performance.now()-start)/1000,status:'completed',
        notes:'Cold browser IndexedDB + HTTP cache; local GLB transfer, decode, model preparation and rendered-ready callback; includes page startup'})
      writeJson('logs/timings_browser.json',timings)
      renderer=await evaluate('window.evidenceRenderer')
      console.log(`GLB load ${run}: ${timings.at(-1).seconds.toFixed(2)}s`)
      if(run===3){
        await evaluate('window.evidence3d.setCallouts(false); window.evidence3d.setMode("front")')
        await wait(2000)
        await evaluate('window.evidenceFrameHouse()')
        await wait(800)
        await screenshot('5_4_Exterior_3D.png')
        await screenshot('captures/test_2_exterior.png')
        await evaluate('window.evidence3d.setMode("dollhouse")')
        await wait(1800)
        await screenshot('captures/test_2_dollhouse_full_house.png')
        const fps=[]
        for(let i=1;i<=3;i++){
          fps.push({run:i,mode:'dollhouse',...(await evaluate('window.evidenceFps(5000)'))})
          console.log(`FPS sample ${i}: ${fps.at(-1).fps.toFixed(2)}`)
        }
        const device={name:'ArchiGen local Windows workstation (automated headless capture)',platform:os.platform(),release:os.release(),
          cpu:os.cpus()[0]?.model,logical_cores:os.cpus().length,ram_gib:Math.round(os.totalmem()/1024**3),
          browser:(await send('Browser.getVersion')).product,renderer,
          conditions:'Headless browser, local server, stationary dollhouse view, full two-storey furnished GLB. This is not an interactive-device user study.',samples:fps}
        writeJson('logs/browser_fps.json',device)
        await evaluate('window.evidenceStore.setState({showRoof:false,activeFloorLevel:0})')
        await wait(800)
        await evaluate('window.evidenceFrameHouse()')
        await wait(800)
        await screenshot('captures/test_2_dollhouse.png')
      }
      writeJson('logs/timings_browser.json',timings)
    }
    await collage('5_7_Same_House_2D_3D.png','Same saved design — Test 2, local version 1',[
      {title:'(a) 2D plan — ground floor of the saved JSON',file:'A3_Two_Storey_Ground.png'},
      {title:'(b) Same ground floor in 3D — roof and upper floor hidden',file:'captures/test_2_dollhouse.png'}])
  } else if(stage==='finish-models') {
    await navigate({kind:'model',test:'test_2_two_storey'},1700,1100)
    await until('window.evidence3d?.ready',100)
    await evaluate('window.evidence3d.setCallouts(false); window.evidence3d.setMode("front")')
    await wait(1800)
    const frame=await evaluate('window.evidenceFrameHouse()')
    console.log(JSON.stringify({exteriorFrame:frame}))
    await wait(1000)
    await screenshot('5_4_Exterior_3D.png')
    await screenshot('captures/test_2_exterior.png')
    await evaluate('window.evidence3d.setMode("dollhouse"); window.evidenceStore.setState({showRoof:false,activeFloorLevel:0})')
    await wait(1800)
    await evaluate('window.evidenceFrameHouse()')
    await wait(1000)
    await screenshot('captures/test_2_dollhouse.png')
    await collage('5_7_Same_House_2D_3D.png','Same saved design — Test 2, local version 1',[
      {title:'(a) Ground-floor 2D plan — saved JSON',file:'A3_Two_Storey_Ground.png'},
      {title:'(b) Same ground floor in 3D — roof and upper floor hidden',file:'captures/test_2_dollhouse.png'}])
  } else throw new Error('Use plans, models or finish-models')
  writeJson(`logs/capture_${stage}.json`,{stage,captures,browser_errors:browserErrors,console_warnings:consoleWarnings,
    harness:'Original app components; offline lighting replaces remote HDR environment only. File-backed local project archives; no MongoDB calls.',
    screenshot_device_scale:1})
  console.log(JSON.stringify({stage,captures:captures.length,browser_errors:browserErrors.length}))
} finally {
  socket?.close(); browser?.kill(); await server.close()
}
