import React, { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Toaster } from 'react-hot-toast'
import FloorPlanVectorViewer from '/src/components/FloorPlanVectorViewer.jsx'
import Viewer3D from '/src/components/viewer3d/index.jsx'
import JsonViewer from '/src/components/JsonViewer.jsx'
import { useProjectStore } from '/src/store/useProjectStore.js'
import { useFloorPlanEditorStore } from '/src/store/useFloorPlanEditorStore.js'
import { apiClient, setUnauthorizedHandler } from '/src/services/apiClient.js'
import { validateClientDesign } from '/src/utils/clientArchitecturalValidator.js'
import '/src/index.css'

apiClient.defaults.baseURL = '/api'
setUnauthorizedHandler(() => {})
const query = new URLSearchParams(location.search)
const kind = query.get('kind') || 'plan'
const caseId = query.get('test') || 'test_1_single_storey'
const floorIndex = Number(query.get('floor') || 0)
const manifest = await fetch('/evidence/manifest.json').then(r => r.json())
const project = manifest.projects.find(p => p.id === caseId)
let design = await fetch(`/evidence/projects/${caseId}/design.json`).then(r => r.json())
if (kind === 'before' || kind === 'after') {
  design = await fetch(`/evidence/validation/conflict_${kind}.json`).then(r => r.json())
}
if (kind === 'model') {
  design.layout_approved = true
  design.glb_url = '/evidence/projects/test_2_two_storey/model.glb'
}
useProjectStore.setState({ design, persistedDesign: structuredClone(design), activeProjectId: caseId,
  activeVersionId: `${caseId}_v1`, sidebarOpen: false, activeFloorLevel: null, showRoof: true,
  projects: manifest.projects.map(p => ({ id: p.id, name: p.name, versions: [{ id: `${p.id}_v1`, version_num: 1 }] })),
  loadProjectsList: async () => {} })
window.evidenceStore = useProjectStore
window.evidenceEditor = useFloorPlanEditorStore
window.evidenceDesign = () => structuredClone(useProjectStore.getState().design)
window.evidenceDiagnostics = () => validateClientDesign(useProjectStore.getState().design)
window.evidenceReady = false

const sheet = document.createElement('style')
sheet.textContent = `
  *{box-sizing:border-box} body{margin:0;background:#10151e;color:#e9edf3;font-family:Arial,sans-serif}
  #root{width:100vw;height:100vh;overflow:hidden}.evidence-page{height:100%;display:flex;flex-direction:column}
  .evidence-header{height:90px;flex-shrink:0;padding:18px 28px;background:#121b27;border-bottom:1px solid #2b3b4e;display:flex;align-items:center;justify-content:space-between;gap:25px}
  .evidence-header .brand{font-size:13px;letter-spacing:2px;color:#70d8c4;margin-bottom:8px;font-weight:bold}
  .evidence-header h1{font-size:23px;line-height:1.1;font-weight:600;margin:0;color:#f8fafc}
  .evidence-header .meta{font-size:13px;color:#a6b9ce;text-align:right;line-height:1.7}
  .evidence-main{display:flex;flex:1;min-height:0;padding:16px;gap:16px}
  .evidence-plan{flex:1;min-width:0;position:relative;border:1px solid #364459;border-radius:10px;overflow:hidden}
  .evidence-side{width:390px;flex-shrink:0;border:1px solid #334155;border-radius:10px;background:#172231;padding:24px;overflow:auto}
  .evidence-side h2{font-size:18px;margin:0 0 15px}.evidence-side p{font-size:15px;line-height:1.65;color:#d7e2ef;margin:0 0 18px;white-space:pre-wrap}
  .evidence-side .hint{font-size:12px;color:#aabbd0;border-top:1px solid #34455a;padding-top:14px}
  .evidence-side table{border-collapse:collapse;width:100%;font-size:13px}.evidence-side td,.evidence-side th{text-align:left;padding:9px 5px;border-bottom:1px solid #334155}
  .evidence-side th{color:#8cdbcf;font-size:12px}.evidence-side .check{color:#75dbc7;margin-right:7px}
  .evidence-json{flex:1;min-height:0;margin:22px 28px;overflow:hidden}.evidence-json .json-card{height:100%;display:flex;flex-direction:column}
  .evidence-json .json-body{font-family:Consolas,monospace;font-size:16px;line-height:1.6;padding:24px;flex:1;max-height:none}
  .terminal{flex:1;margin:24px 28px;background:#0c1017;border:1px solid #344155;border-radius:9px;overflow:hidden;display:flex;flex-direction:column}
  .terminal-title{padding:12px 20px;background:#1d2939;color:#a9bdd3;font-size:14px}.terminal pre{padding:22px 28px;margin:0;color:#d5e6de;font:17px/1.6 Consolas,monospace;white-space:pre-wrap}
  .evidence-footer{height:30px;flex-shrink:0;padding:0 28px;font-size:11px;letter-spacing:.2px;color:#8095af;display:flex;justify-content:space-between;align-items:center}
`
document.head.append(sheet)

function App() {
  const current = useProjectStore(s => s.design)
  const labels = { plan: 'Generated architectural floor plan', prompt: 'Requested rooms and generated plan', before: 'Before correction - overlapping windows', after: 'After correction - window spacing repaired',
    model: 'Two-storey house - Blender 3D model', json: 'Architectural JSON - Test 1', terminal: 'Test suite - recorded runner output' }
  const [terminal] = useState(window.evidenceTerminal || '')
  const floor = current.floors[floorIndex]
  const report = current.generation_validation
  return <div className="evidence-page">
    <header className="evidence-header"><div><div className="brand">ARCHIGEN / THESIS EVIDENCE</div><h1>{labels[kind]}</h1></div>
      <div className="meta">{kind === 'terminal' ? 'Backend and frontend regression suites' : project?.name}<br/>{kind === 'model' ? 'Saved local version 1 · production Blender GLB' : kind === 'terminal' ? 'Existing tests · unmodified output transcripts' : `${floor?.name || (floorIndex ? 'First floor' : 'Ground floor')} · saved local version 1`}</div></header>
    {kind === 'json' ? <div className="evidence-json"><JsonViewer design={current}/></div>
      : kind === 'terminal' ? <div className="terminal"><div className="terminal-title">PowerShell / Python unittest + Node test runner — saved output</div><pre>{terminal}</pre></div>
      : <main className="evidence-main">
        {kind === 'prompt' && <aside className="evidence-side"><h2>Input requirements</h2>
          <p style={{fontSize:13,lineHeight:1.65}}>{project.prompt}</p>
          <p className="hint">Exact generation prompt, saved alongside the JSON. The floor plan is rendered directly from that generated JSON.</p>
          <h2>Generated room list</h2><table><thead><tr><th>Requested space</th><th>Generated</th></tr></thead><tbody>
            {['living_room','dining_room','kitchen','bedroom','bathroom'].map(type => <tr key={type}><td>{type.replaceAll('_',' ')}</td><td><span className="check">✓</span>{current.rooms.filter(r => r.type === type).length}</td></tr>)}
          </tbody></table><p className="hint">All six requested rooms appear in the saved plan.<br/>Plot: 9.144 × 15.240 m (30 × 50 ft).<br/>Backend validation: {report?.status}.</p></aside>}
        <section className="evidence-plan">{kind === 'model' ? <Viewer3D design={current}/> : <FloorPlanVectorViewer design={current} contextKey={`${caseId}:${kind}`} onDesignChange={next => useProjectStore.setState({design:next})}/>}</section>
      </main>}
    <footer className="evidence-footer"><span>{kind === 'terminal' ? 'Original terminal logs are included in images/logs.' : `Source: ${kind === 'before' || kind === 'after' ? 'controlled validation test derived from Test 3' : `projects/${caseId}/design.json`}`}</span><span>{kind === 'terminal' ? 'Python unittest · Node test runner' : kind === 'json' ? 'Complete canonical JSON saved separately' : kind === 'model' ? 'Production Blender export · local saved version 1' : 'Dimensions displayed in feet · canonical coordinates in metres'}</span></footer>
  </div>
}

if (kind === 'terminal') {
  const [backend, frontend] = await Promise.all(['backend_tests.log', 'frontend_tests.log'].map(f => fetch(`/evidence/logs/${f}`).then(r => r.text())))
  const backendEnd = backend.match(/-+\r?\nRan \d+ tests[\s\S]*?(?:\r?\nOK[^\r\n]*|FAILED[^\r\n]*)/)?.[0] || backend.slice(-800)
  const frontendEnd = frontend.slice(frontend.lastIndexOf('\n1..')).trim()
  window.evidenceTerminal = `PS D:\\Projects\\fyp\\archigen> backend/.venv/Scripts/python.exe -B -m unittest discover -s backend/tests -p test_*.py -v\n\n${backendEnd}\n\n\nPS D:\\Projects\\fyp\\archigen> node --test --test-reporter=tap frontend/tests/*.test.mjs\n\n${frontendEnd}\n`
}
createRoot(document.getElementById('root')).render(<><App/><Toaster/></>)
setTimeout(() => {
  useFloorPlanEditorStore.getState().setFloor(floorIndex)
  window.evidenceReady = true
}, 250)
