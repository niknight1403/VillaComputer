'use client'

import { useEffect, useState } from 'react'
import styles from '../app/dashboard.module.css'

interface InstallEvent extends Event {
  prompt(): Promise<unknown>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export function InstallApp() {
  const [event, setEvent] = useState<InstallEvent | null>(null)
  const [standalone, setStandalone] = useState(false)
  const [message, setMessage] = useState('')

  useEffect(() => {
    const media = window.matchMedia('(display-mode: standalone)')
    const sync = () => setStandalone(media.matches || (navigator as Navigator & { standalone?: boolean }).standalone === true)
    const capture = (e: Event) => { e.preventDefault(); setEvent(e as InstallEvent) }
    const installed = () => { setEvent(null); setMessage('Installation vom Browser bestätigt.'); sync() }
    sync()
    media.addEventListener('change', sync)
    window.addEventListener('beforeinstallprompt', capture)
    window.addEventListener('appinstalled', installed)
    return () => {
      media.removeEventListener('change', sync)
      window.removeEventListener('beforeinstallprompt', capture)
      window.removeEventListener('appinstalled', installed)
    }
  }, [])

  async function install() {
    if (!event) return
    setEvent(null)
    try {
      await event.prompt()
      const choice = await event.userChoice
      setMessage(choice.outcome === 'accepted' ? 'Installationsanfrage angenommen.' : 'Installation abgebrochen.')
    } catch { setMessage('Installation über das Browsermenü versuchen.') }
  }

  if (standalone) return null

  return (
    <div className={styles.installPanel}>
      {event && <button className={styles.installButton} type="button" onClick={install}>App installieren</button>}
      <details className={styles.installHelp}>
        <summary>VillaComputer zum Startbildschirm hinzufügen</summary>
        <p>Android: Browsermenü öffnen und „App installieren“ oder „Zum Startbildschirm hinzufügen“ wählen, sofern angeboten. iOS: in Safari über Teilen und „Zum Home-Bildschirm“.</p>
        <p>Die Web-App benötigt eine erreichbare HTTPS-Bereitstellung. Offline-Betrieb und reale Compute-Verbindungen sind nicht enthalten.</p>
      </details>
      <p role="status">{message}</p>
    </div>
  )
}
