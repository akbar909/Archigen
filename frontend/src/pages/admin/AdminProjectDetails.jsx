/* eslint-disable react/prop-types */
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import AdminLoader from '../../components/admin/AdminLoader'
import AdminModelPreview from '../../components/admin/AdminModelPreview'
import { fetchAdminProject, getApiErrorMessage } from '../../services'
import { roomBox } from '../../utils/cadGeometry'
import { normalizeEditorDesign } from '../../utils/roomEditing'

function FloorPreview({ floor, floorNumber }) {
  const rooms = floor.rooms.map((room) => ({ room, box: roomBox(room) }))
  const left = Math.min(...rooms.map(({ box }) => box.x)) - 0.5
  const right = Math.max(...rooms.map(({ box }) => box.right)) + 0.5
  const bottom = Math.min(...rooms.map(({ box }) => box.y)) - 0.5
  const top = Math.max(...rooms.map(({ box }) => box.top)) + 0.5

  return (
    <svg role="img" aria-label={`Floor ${floorNumber} room layout`} viewBox={`${left} ${-top} ${right - left} ${top - bottom}`}>
      {rooms.map(({ room, box }, index) => (
        <g key={room.id ?? index}>
          <rect x={box.x} y={-box.top} width={box.width} height={box.depth} fill="var(--bg-tertiary)" stroke="var(--text-muted)" strokeWidth=".04" />
          <text x={box.x + box.width / 2} y={-box.y - box.depth / 2} textAnchor="middle" dominantBaseline="middle" fontSize=".24" fill="var(--text-primary)">
            {room.name || room.type?.replaceAll('_', ' ')}
          </text>
        </g>
      ))}
    </svg>
  )
}

export default function AdminProjectDetails() {
  const { projectId } = useParams()
  const [params, setParams] = useSearchParams()
  const versionId = params.get('version') || undefined
  const fromPage = params.get('fromPage')
  const requestKey = `${projectId}/${versionId ?? ''}`
  const [result, setResult] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchAdminProject(projectId, versionId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setResult({ requestKey, data })
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          setResult({ requestKey, error: getApiErrorMessage(error, 'Could not load project') })
        }
      })
    return () => controller.abort()
  }, [projectId, versionId, requestKey])

  const current = result?.requestKey === requestKey ? result : null
  const { project, versions, version } = current?.data ?? {}
  const modelUrl = version?.glb_url || version?.design?.glb_url || version?.design?.model_url
  const floors = version?.design ? normalizeEditorDesign(version.design).floors : []
  const floorPreviews = floors.map((floor, index) => ({
    floor,
    number: Number(floor.level ?? index) + 1,
  })).filter(({ floor }) => floor.rooms.length)

  return (
    <section className={`admin-project${current ? '' : ' admin-project-loading'}`}>
      <Link to={{ pathname: '/admin/projects', search: fromPage ? `?page=${encodeURIComponent(fromPage)}` : '' }} className="admin-project-back">
        <ArrowLeft size={16} /> Back to projects
      </Link>
      {!current && <AdminLoader label="Loading project…" />}
      {current?.error && <p role="alert">{current.error}</p>}
      {project && (
        <>
          <div className="admin-project-heading">
            <div>
              <h1>{project.name || 'Untitled Project'}</h1>
              <p>{project.style} · {project.user_id ? `User ${project.user_id.slice(-6)}` : 'Unknown owner'}</p>
            </div>
            {version && (
              <label>
                Version
                <select value={version.id} onChange={(event) => setParams((current) => {
                  current.set('version', event.target.value)
                  return current
                })}>
                  {versions.map((item) => <option key={item.id} value={item.id}>Version {item.version_num}</option>)}
                </select>
              </label>
            )}
          </div>
          {modelUrl && (
            <section className="admin-project-card">
              <h2>3D model</h2>
              <AdminModelPreview key={version.id} url={modelUrl} design={version.design} />
            </section>
          )}
          {floorPreviews.map(({ floor, number }) => (
            <section className="admin-project-card" key={floor.id ?? number}>
              <h2>Floor {number} layout</h2>
              <FloorPreview floor={floor} floorNumber={number} />
            </section>
          ))}
          {!modelUrl && floorPreviews.length === 0 && (
            <p>{version ? 'This version has no design preview.' : 'This project has no saved versions.'}</p>
          )}
        </>
      )}
    </section>
  )
}
