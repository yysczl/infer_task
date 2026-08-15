const TRUE_VALUES = new Set(['1', 'true', 'yes', 'on'])

const readBoolean = (value) => TRUE_VALUES.has(String(value ?? '').trim().toLowerCase())

export const isDemoMode = readBoolean(import.meta.env.VITE_DEMO_MODE)
export const apiBaseUrl = String(import.meta.env.VITE_API_BASE_URL ?? '').trim()
export const demoUserTag = String(import.meta.env.VITE_DEMO_USER_TAG ?? 'demo-user').trim() || 'demo-user'

const configuredDelay = Number(import.meta.env.VITE_MOCK_DELAY)
export const mockDelay = Number.isFinite(configuredDelay) && configuredDelay >= 0
  ? configuredDelay
  : 350
