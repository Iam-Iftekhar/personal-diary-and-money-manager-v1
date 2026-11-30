import { useCallback, useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

function currentTheme(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
}

function themeForcedByUrl(): boolean {
  try {
    return new URLSearchParams(window.location.search).has('theme')
  } catch {
    return false
  }
}

export function useTheme(): { theme: Theme; toggleTheme: () => void } {
  const [theme, setTheme] = useState<Theme>(currentTheme)
  // A link that names an appearance shows that appearance, but must not
  // overwrite the preference this device already holds.
  const [forced, setForced] = useState<boolean>(themeForcedByUrl)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', theme === 'dark' ? '#131311' : '#F6F2EA')
    if (forced) return
    try {
      localStorage.setItem('ifty.theme', theme)
    } catch {
      // Private-mode storage failures must not break the interface.
    }
  }, [theme, forced])

  const toggleTheme = useCallback(() => {
    setForced(false)
    setTheme((previous) => (previous === 'dark' ? 'light' : 'dark'))
  }, [])

  return { theme, toggleTheme }
}
