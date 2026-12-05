import assert from 'node:assert/strict'
import test from 'node:test'
import * as THREE from 'three'
import { clampFurniturePosition, clampMountHeight, ceilingMountedPosition, furnitureDragTarget,
  removeFurnitureById, updateFurnitureById } from './designEditing.js'
import { prepareAssetModel, objectDimensions } from './assetModel.js'

test('wardrobe deletion survives JSON save/reload and leaves the source version intact', () => {
  const wardrobe = { id: 'wardrobe', category: 'wardrobe' }
  const source = { furniture: [wardrobe], rooms: [{ id: 'bedroom', furniture: [wardrobe] }],
    floors: [{ furniture: [wardrobe], rooms: [{ id: 'bedroom', furniture: [wardrobe] }] }] }
  const draft = structuredClone(source)
  removeFurnitureById(draft, 'wardrobe')
  removeFurnitureById(draft, 'wardrobe')
  const saved = JSON.parse(JSON.stringify(draft))
  assert.deepEqual(saved.deleted_furniture_ids, ['wardrobe'])
  assert.equal(saved.furniture.length, 0)
  assert.equal(saved.rooms[0].furniture.length, 0)
  assert.equal(saved.floors[0].furniture.length, 0)
  assert.equal(saved.floors[0].rooms[0].furniture.length, 0)
  assert.equal(source.furniture.length, 1)
  assert.equal(source.deleted_furniture_ids, undefined)
})

test('saved fixture with legacy floor Z is rendered below the correct room ceiling', () => {
  const fixture = { ceiling_mounted: true, position: { x: 2, y: 3, z: 0 }, dimensions: { height: 0.4 } }
  const room = { position: { z: 3.4 }, dimensions: { height: 3.4 } }
  const position = ceilingMountedPosition(fixture, room)
  assert.ok(Math.abs(position.z - 6.34) < 0.00001)
  assert.equal(position.x, 2)
  assert.equal(position.y, 3)
  assert.equal(fixture.position.z, 0)
})

test('curtain height nudges stay above the floor and below the ceiling', () => {
  const curtain = { dimensions: { width: 1.5, height: 2.2, depth: 0.1 } }
  const room = { dimensions: { height: 3 } }
  assert.equal(clampMountHeight(curtain, room, 0.1 + 0.1), 0.2)
  assert.equal(clampMountHeight(curtain, room, -0.1), 0)
  assert.ok(Math.abs(clampMountHeight(curtain, room, 10) - 0.7) < 0.0001)
})

test('rotated furniture remains inside room bounds throughout dragging', () => {
  const room = { bounds: { x: 10, y: 12, width: 4, depth: 4 } }
  const item = { dimensions: { width: 1, depth: 0.6, height: 0.7 }, rotation: 45 }
  const pos = clampFurniturePosition(item, room, { x: 99, y: -20 })
  const half = (1 + 0.6) / Math.sqrt(2) / 2
  assert.ok(pos.x + half <= 14 - 0.139)
  assert.ok(pos.y - half >= 12 + 0.139)
})

test('wall decor slides along its own wall and avoids a window', () => {
  const room = { id: 'dining', bounds: { x: 5, y: 8, width: 5, depth: 4 },
    openings: [{ wall_id: 'dining:north', position: { x: 7.5 }, width: 1.5, height: 2 }] }
  const item = { wall_mounted: true, wall_side: 'back', wall_id: 'dining:north',
    mount_height: 1, rotation: 180, dimensions: { width: 0.8, depth: 0.08, height: 0.6 } }
  const pos = clampFurniturePosition(item, room, { x: 7.5, y: -100 })
  assert.equal(pos.y, 8.16)
  assert.ok(Math.abs(pos.x - 7.5) >= 1.25 - 0.001)
})

test('3D furniture drag reassigns room ownership without deleting the asset or its tabletop item', () => {
  const a = { id: 'a', position: { x: 0, y: 0, z: 0 }, dimensions: { width: 4, depth: 4, height: 3 } }
  const b = { ...a, id: 'b', position: { x: 4, y: 0, z: 0 } }
  const upper = { ...b, id: 'upstairs', position: { x: 8, y: 0, z: 3 } }
  const table = { id: 'table', room_id: a.id, roomId: a.id, position: { x: 2, y: 2, z: 0 },
    dimensions: { width: 1, depth: 1, height: .75 } }
  const clock = { id: 'clock', room_id: a.id, support_id: table.id, support_origin: table.position,
    position: { x: 2, y: 2, z: .752 }, dimensions: { width: .2, depth: .2, height: .2 } }
  a.furniture = [table, clock]
  const draft = structuredClone({ rooms: [a, b, upper], furniture: [table, clock],
    floors: [{ rooms: [a, b], furniture: [table, clock] }, { rooms: [upper], furniture: [] }] })
  assert.equal(furnitureDragTarget(draft, table, a, { x: 9, y: 2 }), null)
  draft.floors[0].stair_openings = [{ position: { x: 5.2, y: 1.4 }, dimensions: { width: 1.5, depth: 1.5 } }]
  assert.equal(furnitureDragTarget(draft, table, a, { x: 6, y: 2 }), null)
  const point = { x: 7.3, y: 3.3, z: 0 }
  assert.equal(furnitureDragTarget(draft, table, a, point).room.id, b.id)
  const saved = JSON.parse(JSON.stringify(updateFurnitureById(draft, table.id, { room_id: b.id, position: point })))
  for (const rooms of [saved.rooms, saved.floors[0].rooms]) {
    assert.deepEqual(rooms[0].furniture, [])
    assert.deepEqual(rooms[1].furniture.map(item => [item.id, item.room_id]), [['table', 'b'], ['clock', 'b']])
  }
  assert.equal(saved.furniture.length, 2)
  assert.equal(saved.floors[0].furniture.length, 2)
  assert.equal(saved.furniture.find(item => item.id === 'clock').position.x, point.x)
  assert.equal(saved.deleted_furniture_ids, undefined)
})

test('wall decor can cross aligned facade sections while keeping clear of upper-floor openings', () => {
  const room = (id, x) => ({ id, position: { x, y: 0, z: 3 }, dimensions: { width: 4, depth: 4, height: 3 } })
  const a = room('a', 0), b = room('b', 4)
  const wall = (id, x, roomId, y = 0) => ({ id, type: 'exterior', start: { x, y, z: 3 },
    end: { x: x + 4, y, z: 3 }, thickness: .2, connected_rooms: [roomId] })
  const design = { floors: [{ rooms: [a, b], walls: [wall('left', 0, 'a'), wall('right', 4, 'b', .3)] }] }
  const item = { room_id: 'a', wall_id: 'left', wall_side: 'back', wall_face: 'exterior',
    wall_mounted: true, dimensions: { width: .6, depth: .05, height: .5 }, mount_height: 1 }
  const point = { x: 6, y: -.137, z: 3 }
  assert.equal(furnitureDragTarget(design, item, a, point), null)
  design.floors[0].walls[1] = wall('right', 4, 'b')
  const target = furnitureDragTarget(design, item, a, point)
  assert.equal(target.room.id, 'b')
  assert.equal(target.mounting.wall_id, 'right')
  assert.equal(target.mounting.wall_anchor.y, -.1)
  const placed = clampFurniturePosition({ ...item, ...target.mounting }, { ...b, openings: [
    { wall_id: 'right', position: { x: 6, z: 3.8 }, width: 1, height: 1 },
  ] }, point)
  assert.ok(Math.abs(placed.x - 6) >= .9 - .001)
  assert.ok(placed.y < -.1)
})

test('replacement model retains authored proportions and measured size', () => {
  const scene = new THREE.Group()
  scene.add(new THREE.Mesh(new THREE.BoxGeometry(4, 2, 1), new THREE.MeshStandardMaterial()))
  const normalized = prepareAssetModel(scene, { dimensions: { width: 2, height: 2, depth: 2 } })
  const root = new THREE.Group()
  root.add(normalized.object)
  root.scale.fromArray(normalized.scale)
  const dims = objectDimensions(root)
  assert.equal(dims.width, 2)
  assert.equal(dims.height, 1)
  assert.equal(dims.depth, 0.5)
  assert.equal(scene.children[0].scale.x, 1)
})
