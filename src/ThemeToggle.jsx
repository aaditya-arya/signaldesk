import { useEffect, useState } from 'react'
import { Moon, Sun } from 'lucide-react'

export function ThemeToggle() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'light')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#111523' : '#edf3f2')
    try { localStorage.setItem('signaldesk-theme', theme) } catch { /* Storage can be disabled; the toggle still works. */ }
  }, [theme])
  useEffect(() => {
    function sync(event) {
      if (event.key === 'signaldesk-theme' && ['light', 'dark'].includes(event.newValue)) setTheme(event.newValue)
    }
    window.addEventListener('storage', sync)
    return () => window.removeEventListener('storage', sync)
  }, [])
  return <button className="theme-toggle" type="button" role="switch" aria-checked={theme === 'dark'} aria-label="Dark mode" title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
    <span className="theme-toggle-thumb" /><Sun size={15} aria-hidden="true" /><Moon size={15} aria-hidden="true" />
  </button>
}
