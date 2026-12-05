import { apiClient, getApiErrorMessage } from './apiClient'

export async function fetchAdminUsers(page = 1, limit = 10, signal) {
  const { data } = await apiClient.get('/admin/users', { params: { page, limit }, signal })
  return data
}

export async function fetchAdminUser(userId) {
  const { data } = await apiClient.get(`/admin/users/${userId}`)
  return data
}

export async function updateAdminUserRole(userId, role) {
  const { data } = await apiClient.patch(`/admin/users/${userId}/role`, { role })
  return data
}

export async function deleteAdminUser(userId) {
  const { data } = await apiClient.delete(`/admin/users/${userId}`)
  return data
}

export async function fetchAdminProjects(page = 1, limit = 10, signal) {
  const { data } = await apiClient.get('/admin/projects', { params: { page, limit }, signal })
  return data
}

export async function fetchAdminProject(projectId, versionId, signal) {
  const { data } = await apiClient.get(`/admin/projects/${encodeURIComponent(projectId)}`, {
    params: { version_id: versionId },
    signal,
  })
  return data
}

export async function deleteAdminProject(projectId) {
  const { data } = await apiClient.delete(`/admin/projects/${projectId}`)
  return data
}

export async function fetchAdminStats() {
  const { data } = await apiClient.get('/admin/stats')
  return data
}

export async function fetchAdminHealth() {
  const { data } = await apiClient.get('/admin/health')
  return data
}

export { getApiErrorMessage }
