const presets = [
  ['Open frontage', [], 'none'],
  ['Gate only', [], 'site'],
  ['Front wall + gate', ['front'], 'site'],
  ['Side walls + gate', ['left', 'right'], 'site'],
  ['House entrance gate', [], 'integrated'],
  ['Full enclosure', ['front', 'left', 'right', 'back'], 'site'],
  ['Front courtyard', ['front', 'left', 'right'], 'site', 'house'],
]
const edges = { left: 'M8 72 V7', back: 'M8 7 H106', right: 'M106 7 V72', front: 'M8 72 H44 M70 72 H106' }
const field = 'w-full rounded-md border border-white/15 bg-slate-900 px-2 py-1.5 text-xs text-white'

export default function FrontageControls({ value, onChange, disabled, exterior }) {
  const config = {
    sides: exterior?.boundary_wall?.enabled ? Object.keys(edges) : [],
    gate: exterior?.gate && exterior.gate.enabled !== false ? 'site' : 'none',
    height: 1.8, material: 'concrete', connection: 'plot', ...value,
  }
  const { sides, gate, connection } = config
  const selected = presets.findIndex(([, walls, type, join = 'plot']) =>
    type === gate && join === connection && walls.length === sides.length && walls.every(s => sides.includes(s)))
  const update = change => onChange({ ...config, ...change })
  return <fieldset disabled={disabled} className="min-w-0 rounded-xl border border-white/10 bg-white/[.03] p-3 text-xs text-white/80 space-y-3">
    <legend className="px-1 text-[11px] font-bold uppercase tracking-wider text-emerald-400">Entrance & boundary walls</legend>
    <div className="flex flex-wrap items-center gap-3">
      <svg viewBox="0 0 114 90" width="112" role="img" aria-label="Frontage preview from the road">
        <path d="M8 72 V7 H106 V72 Z" fill="none" stroke="#64748b" strokeDasharray="3 3"/>
        <rect x="25" y="19" width="64" height="32" rx="2" fill="#334155" stroke="#94a3b8"/>
        <text x="57" y="38" textAnchor="middle" fill="#e2e8f0" fontSize="9">House</text>
        {sides.map(side => <path key={side} d={connection === 'house' && side === 'left' ? 'M8 72 V51 H25' :
          connection === 'house' && side === 'right' ? 'M106 72 V51 H89' : edges[side]} fill="none" stroke="#34d399" strokeWidth="3"/>)}
        {gate !== 'none' && <path d={gate === 'site' ? 'M44 72 H70' : 'M44 51 H70'} stroke="#67e8f9" strokeWidth="4"/>}
        <text x="57" y="86" fill="#94a3b8" fontSize="9" textAnchor="middle">Road</text>
      </svg>
      <div className="flex-1 min-w-[145px] space-y-2">
        <label className="block">Frontage
          <select className={field} value={selected} onChange={e => {
            const [, walls, type, join = 'plot'] = presets[e.target.value]
            update({ sides: walls, gate: type, connection: join })
          }}>
            <option disabled value="-1">Custom</option>
            {presets.map(([title], i) => <option key={title} value={i}>{title}</option>)}
          </select>
        </label>
        <label className="block">Gate position
          <select className={field} value={gate} onChange={e => update({ gate: e.target.value })}>
            <option value="none">No gate</option><option value="site">At the road</option><option value="integrated">In garage or main doorway</option>
          </select>
        </label>
      </div>
    </div>
    <div className="flex flex-wrap gap-2">{['front', 'left', 'right', 'back'].map(s =>
      <label key={s} className="cad-check flex items-center gap-1 capitalize whitespace-nowrap">
        <input type="checkbox" className="accent-emerald-400" checked={sides.includes(s)}
          onChange={e => update({ sides: e.target.checked ? [...sides, s] : sides.filter(v => v !== s) })}/>{s} wall
      </label>)}</div>
    {sides.some(s => ['left','right'].includes(s)) && <label className="block">Side walls
      <select className={field} value={connection} onChange={e => update({ connection: e.target.value })}>
        <option value="plot">Along the plot</option><option value="house">Return to house corners</option>
      </select>
    </label>}
    {!!sides.length && <div className="grid grid-cols-2 gap-2">
      <label>Wall height<select className={field} value={config.height} onChange={e => update({ height: Number(e.target.value) })}>
        {Array.from(new Set([.6,.9,1.2,1.5,1.8,2.1,2.4,2.7,3,config.height])).map(h => <option key={h} value={h}>{h} m</option>)}
      </select></label>
      <label>Finish<select className={field} value={config.material} onChange={e => update({ material: e.target.value })}>
        <option value="concrete">Concrete</option><option value="wall_brick">Brick</option><option value="wall_painted">Paint</option><option value="wall_wood">Wood</option>
      </select></label>
    </div>}
    <p className="text-[11px] text-slate-400">Left and right are shown as you face the house from the road.</p>
  </fieldset>
}
