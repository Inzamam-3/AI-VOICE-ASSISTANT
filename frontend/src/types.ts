export type Stage = 'offline' | 'connecting' | 'waiting' | 'listening' | 'transcribing' | 'thinking' | 'speaking' | 'clarifying'
export type Transport = 'offline' | 'connecting' | 'connected' | 'reconnecting'
export interface Message { id: string; role: 'user' | 'agent'; text: string }
export interface ContextData {
  data_mode: 'demo' | 'live'
  schedule: { date: string; slots: string[] }[]
  deliveries: { order_id: string; part_name: string; status: string; eta_iso: string; updated_at: string }[]
}
export interface SessionToken { token: string; url: string; room: string }
export interface ConnectionSettings { base_url: string; model: string; key_configured: boolean }
export interface ConnectionInput { base_url: string; model: string; api_key?: string; clear_key?: boolean }
export class RequestError extends Error {
  constructor(public status: number, message: string) { super(message) }
}
export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try { response = await fetch(path, init) }
  catch { throw new RequestError(0, 'The local service is unavailable. Please try again.') }
  const data: unknown = await response.json().catch(() => undefined)
  if (!response.ok) {
    const message = data && typeof data === 'object' && 'message' in data && typeof data.message === 'string'
      ? data.message : 'The request could not be completed. Please try again.'
    throw new RequestError(response.status, message)
  }
  if (!data) throw new RequestError(502, 'The service returned an unexpected response.')
  return data as T
}
export const jsonBody = (data: unknown): RequestInit => ({
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
})
