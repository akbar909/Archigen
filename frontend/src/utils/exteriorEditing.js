import { Box3, Raycaster, Vector3 } from 'three'
import { wallMountNormal, wallMountRotation, snapToWallPlane } from './wallMount.js'

export function isRoofDecorAsset(asset) {
  return Boolean(asset.model_path && ['ground_decor', 'roof_asset'].includes(asset.group)
    && !['wall', 'ceiling', 'tabletop'].includes(asset.mounting?.surface))
}

export function createRoofDecor(asset, selection, id) {
  const { hitPoint, surfaceObject, surfaceNormal } = selection
  if (!isRoofDecorAsset(asset) || !hitPoint || !surfaceObject || !(surfaceNormal?.y >= 0.999)) return null
  const bounds = new Box3().setFromObject(surfaceObject, true)
  const placementBounds = { minX: bounds.min.x, maxX: bounds.max.x, minY: -bounds.max.z, maxY: -bounds.min.z }
  const { width, depth } = asset.dimensions || {}
  if (!(width > 0 && depth > 0 && width <= bounds.max.x - bounds.min.x && depth <= bounds.max.z - bounds.min.z)) return null

  const item = {
    id, name: asset.name, category: asset.category, asset: asset.category,
    asset_id: asset.asset_id || asset.id, model_id: asset.id, model_path: asset.model_path, s3_key: asset.s3_key,
    asset_group: asset.group, room_id: 'exterior_ground', roof_placed: true,
    canonical_yaw_offset_deg: asset.canonical_yaw_offset_deg || 0, canonical_pitch_offset_deg: asset.canonical_pitch_offset_deg || 0,
    dimensions: { ...asset.dimensions }, rotation: 0, rotation_y: 0,
    placement_bounds: placementBounds,
    client_edited_3d: true, placement_hint: 'user_exact',
  }
  item.position = clampExteriorPosition(item, { x: hitPoint.x, y: -hitPoint.z, z: hitPoint.y })

  // A roof mesh can contain cutouts or sections at different heights.
  const ray = new Raycaster(new Vector3(), new Vector3(0, -1, 0), 0, 0.04)
  const { x, y, z } = item.position
  const halfWidth = Math.max(0, width / 2 - 0.001)
  const halfDepth = Math.max(0, depth / 2 - 0.001)
  const footprint = [[0, 0], [-halfWidth, -halfDepth], [-halfWidth, halfDepth], [halfWidth, -halfDepth], [halfWidth, halfDepth]]
  const supported = footprint.every(([dx, dy]) => {
    ray.ray.origin.set(x + dx, z + 0.02, -(y + dy))
    return ray.intersectObject(surfaceObject, false).length > 0
  })
  return supported ? item : null
}

export function clampExteriorPosition(item, position) {
  const result = { ...position }
  const bounds = item.boundary_bounds || item.placement_bounds
  if (!bounds) return result // Older outdoor placements have no measured ground bounds.
  const dims = item.dimensions || {}
  const angle = (Number(item.rotation) || 0) * Math.PI / 180
  const halfX = (Math.abs(Math.cos(angle)) * (Number(dims.width) || 1) + Math.abs(Math.sin(angle)) * (Number(dims.depth) || 1)) / 2
  const halfY = (Math.abs(Math.sin(angle)) * (Number(dims.width) || 1) + Math.abs(Math.cos(angle)) * (Number(dims.depth) || 1)) / 2
  const clamp = (value, min, max, half) => Math.max(min + Math.min(half, (max - min) / 2),
    Math.min(max - Math.min(half, (max - min) / 2), value))
  if (!item.wall_mounted || Math.abs(item.wall_normal?.z || 0) > 0.5) result.x = clamp(result.x, bounds.minX, bounds.maxX, halfX)
  if (!item.wall_mounted || Math.abs(item.wall_normal?.x || 0) > 0.5) result.y = clamp(result.y, bounds.minY, bounds.maxY, halfY)
  return item.wall_mounted ? snapToWallPlane(result, item) : result
}

export function createBoundaryDecor(asset, selection, id) {
  const bounds = selection.boundaryBounds
  const hit = selection.hitPoint
  const normal = wallMountNormal(null, selection.surfaceNormal)
  if (!bounds || !hit || !normal || Math.abs(selection.surfaceNormal?.y || 0) > 0.5 || !asset.model_path) return null
  const alongX = Math.abs(normal.z) > 0.5
  if (asset.dimensions.width > (alongX ? bounds.maxX - bounds.minX : bounds.maxY - bounds.minY)
    || asset.dimensions.height > bounds.height) return null
  const side = alongX ? (normal.z > 0 ? 'front' : 'back') : (normal.x > 0 ? 'left' : 'right')
  const item = {
    id, name: asset.name, category: asset.category, asset: asset.category,
    asset_id: asset.asset_id || asset.id, model_id: asset.id, model_path: asset.model_path, s3_key: asset.s3_key,
    asset_group: asset.group, mounting: asset.mounting,
    canonical_yaw_offset_deg: asset.canonical_yaw_offset_deg || 0, canonical_pitch_offset_deg: asset.canonical_pitch_offset_deg || 0,
    dimensions: { ...asset.dimensions }, room_id: 'exterior_ground', wall_mounted: true,
    wall_id: selection.wallId, wall_side: side, wall_normal: normal, wall_anchor: { x: hit.x, y: -hit.z },
    boundary_bounds: { ...bounds }, position: { x: hit.x, y: -hit.z, z: bounds.base },
    mount_height: Math.max(0, Math.min(bounds.height - asset.dimensions.height, hit.y - bounds.base - asset.dimensions.height / 2)),
    rotation: wallMountRotation(side, normal), rotation_y: wallMountRotation(side, normal),
    client_edited_3d: true, placement_hint: 'wall_exact',
  }
  item.position = clampExteriorPosition(item, item.position)
  return item
}
