/**
 * SignalDesk Fluid Motion Engine
 * - Global coordinate-accurate click ripple + tactile spring press on EVERY interactive element
 * - Directional swipe + clip-path crop navigation between tabs
 * - Pointer sheen tracking on cards & panels
 */

const INTERACTIVE_SELECTOR = [
  'button',
  'a[href]',
  'summary',
  '[role="button"]',
  '[role="tab"]',
  '.s3d-card',
  '.s3d-clickable',
  '.mp-news-card',
  '.mp-stage',
  '.sd-toggle',
  '.engine-lead',
].join(',')

let installed = false

export function prefersReducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

/**
 * Spawns a fluid luminous click ripple + crisp crop pulse from exact click coordinates
 * on every interactive element across the entire website.
 */
export function installGlobalFluidClicks() {
  if (installed || typeof document === 'undefined') return () => {}
  installed = true

  const onPointerDown = (e) => {
    if (prefersReducedMotion()) return
    if (e.button !== 0 && e.pointerType === 'mouse') return
    const target = e.target?.closest?.(INTERACTIVE_SELECTOR)
    if (!target || target.disabled || target.getAttribute('aria-disabled') === 'true') return

    const rect = target.getBoundingClientRect()
    if (rect.width < 12 || rect.height < 12) return

    // Tactile spring press class
    target.classList.remove('s3d-pressed-pop')
    target.classList.add('s3d-pressing')
    const release = () => {
      target.classList.remove('s3d-pressing')
      target.classList.add('s3d-pressed-pop')
      window.setTimeout(() => target.classList.remove('s3d-pressed-pop'), 340)
      window.removeEventListener('pointerup', release)
      window.removeEventListener('pointercancel', release)
    }
    window.addEventListener('pointerup', release, { once: true })
    window.addEventListener('pointercancel', release, { once: true })

    // Ensure host can clip the ripple smoothly without breaking sticky/fixed positioning
    const cs = window.getComputedStyle(target)
    if (cs.position === 'static') {
      target.dataset.s3dOrigPos = '1'
      target.style.position = 'relative'
    }
    if (cs.overflow === 'visible') {
      target.classList.add('s3d-ripple-host')
    }

    const size = Math.max(rect.width, rect.height) * 1.45
    const x = (e.clientX || rect.left + rect.width / 2) - rect.left - size / 2
    const y = (e.clientY || rect.top + rect.height / 2) - rect.top - size / 2

    const wave = document.createElement('span')
    wave.className = 's3d-click-ripple'
    wave.style.width = `${size}px`
    wave.style.height = `${size}px`
    wave.style.left = `${x}px`
    wave.style.top = `${y}px`
    target.appendChild(wave)
    window.setTimeout(() => wave.remove(), 620)
  }

  // Smooth interactive pointer spotlight across glass cards & panels
  const onPointerMove = (e) => {
    if (prefersReducedMotion() || e.pointerType !== 'mouse') return
    const card = e.target?.closest?.('.panel, .mp-card, .sd-section, .mp-news-card, .s3d-clean-row')
    if (!card) return
    const rect = card.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    const px = ((e.clientX - rect.left) / rect.width) * 100
    const py = ((e.clientY - rect.top) / rect.height) * 100
    card.style.setProperty('--mx', `${px.toFixed(1)}%`)
    card.style.setProperty('--my', `${py.toFixed(1)}%`)
  }

  document.addEventListener('pointerdown', onPointerDown, { passive: true })
  document.addEventListener('pointermove', onPointerMove, { passive: true })

  return () => {
    document.removeEventListener('pointerdown', onPointerDown)
    document.removeEventListener('pointermove', onPointerMove)
    installed = false
  }
}

/**
 * Trigger a brief crisp crop-focus highlight pulse on any DOM element (e.g. after scrolling to a section).
 */
export function pulseCropFocus(el) {
  if (!el || prefersReducedMotion()) return
  el.classList.remove('s3d-crop-focus')
  // Force reflow so rapid re-clicks replay cleanly
  void el.offsetWidth
  el.classList.add('s3d-crop-focus')
  window.setTimeout(() => el.classList.remove('s3d-crop-focus'), 900)
}
