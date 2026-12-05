import { apiClient } from './apiClient'

export async function register(payload) {
  const { data } = await apiClient.post('/auth/register', payload)
  return data
}

export async function login(payload) {
  const { data } = await apiClient.post('/auth/login', payload)
  return data
}

export async function startGuestSession() {
  const { data } = await apiClient.post('/auth/guest')
  return data
}

export async function previewGuestSample(slug) {
  const { data } = await apiClient.get(`/guest/samples/${encodeURIComponent(slug)}`)
  return data
}

export async function openGuestSample(slug) {
  const { data } = await apiClient.post(`/guest/samples/${encodeURIComponent(slug)}/open`)
  return data
}
