import type { Metadata, Viewport } from 'next'
import './globals.css'
import { Providers } from '@/components/providers'

export const viewport: Viewport = { themeColor: '#080e19', viewportFit: 'cover' }

export const metadata: Metadata = {
  title: 'VillaComputer — Quantum Compute Infinity',
  icons: { icon: '/icons/192', apple: '/icons/192' },
  appleWebApp: { capable: true, title: 'VillaComputer', statusBarStyle: 'black-translucent' },
  description: 'VillaComputer source audit and release-gate status. Unverified compute services are reported honestly.'
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html
      lang="de"
      data-color-mode="dark"
      data-light-theme="light"
      data-dark-theme="dark"
      suppressHydrationWarning
    >
      <body suppressHydrationWarning>
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
