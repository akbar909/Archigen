import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchUploadedAssetCatalog } from '../../services'
import { alignWallFurniture, ceilingMountedPosition, findRoomById, roomHasUpperFloor } from '../../utils/designEditing'
import { furnitureCatalogAsset, mountWallFixture } from '../../utils/fixtureMounting'

export default function useViewerAssets(design, loadCatalog = true) {
  const [uploadedAssets, setUploadedAssets] = useState([])
  const [assetCatalogReady, setAssetCatalogReady] = useState(false)
  const replaceUploadedAsset = useCallback((fresh) => {
    if (!fresh?.s3_key) return
    setUploadedAssets((current) => current.map((asset) => asset.s3_key === fresh.s3_key ? fresh : asset))
  }, [])

  useEffect(() => {
    if (!loadCatalog) return undefined
    let cancelled = false
    const reload = () => fetchUploadedAssetCatalog()
      .then((data) => {
        if (!cancelled) setUploadedAssets(Array.isArray(data?.assets) ? data.assets : [])
      })
      .catch(() => {})
      .finally(() => { if (!cancelled) setAssetCatalogReady(true) })
    reload()
    window.addEventListener('focus', reload)
    return () => {
      cancelled = true
      window.removeEventListener('focus', reload)
    }
  }, [loadCatalog])

  const hiddenBlenderFurnitureIds = useMemo(() => (
    Array.isArray(design?.deleted_furniture_ids) ? design.deleted_furniture_ids : []
  ), [design?.deleted_furniture_ids])

  const editableFurniture = useMemo(() => {
    const unique = new Map()
    const add = (items) => {
      if (!Array.isArray(items)) return
      items.forEach((item) => {
        if (item?.id && !unique.has(item.id)) unique.set(item.id, item)
      })
    }
    design?.floors?.forEach((floor) => add(floor?.furniture))
    add(design?.furniture)
    design?.rooms?.forEach((room) => add(room?.furniture))
    add(design?.exterior?.assets)
    const urlByKey = new Map(uploadedAssets.map((asset) => [asset.s3_key, asset.model_path]))
    const deleted = new Set(hiddenBlenderFurnitureIds.map(String))
    return [...unique.values()].filter((item) => !deleted.has(String(item.id))).map((item) => (
      item?.s3_key && urlByKey.get(item.s3_key)
        ? { ...item, model_path: urlByKey.get(item.s3_key),
          canonical_yaw_offset_deg: uploadedAssets.find((a) => a.s3_key === item.s3_key)?.canonical_yaw_offset_deg || 0,
          canonical_pitch_offset_deg: uploadedAssets.find((a) => a.s3_key === item.s3_key)?.canonical_pitch_offset_deg || 0,
          mounting: uploadedAssets.find((a) => a.s3_key === item.s3_key)?.mounting }
        : item
    )).map((item) => {
      const room = findRoomById(design, item.room_id || item.roomId)
      const asset = furnitureCatalogAsset(item, uploadedAssets)
      item = mountWallFixture(item, room, asset)
      if (item.wall_mounted) return alignWallFurniture(item, room, asset)
      return item.ceiling_mounted && room
        ? { ...item, position: ceilingMountedPosition(item, room, roomHasUpperFloor(design, room)) }
        : item
    })
  }, [design, uploadedAssets, hiddenBlenderFurnitureIds])

  return { uploadedAssets, assetCatalogReady, replaceUploadedAsset, editableFurniture, hiddenBlenderFurnitureIds }
}
