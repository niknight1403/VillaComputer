import { ImageResponse } from 'next/og'

export const dynamic = 'force-static'

export function generateStaticParams() {
  return [{ size: '192' }, { size: '512' }]
}

export async function GET(_request: Request, { params }: { params: Promise<{ size: string }> }) {
  const { size } = await params
  if (size !== '192' && size !== '512') return new Response('Not found', { status: 404 })
  const width = Number(size)
  return new ImageResponse(
    (
      <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#080e19' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: '70%', height: '70%', borderRadius: '50%', border: width * .014 + 'px solid #5379aa', background: '#142338' }}>
          <div style={{ display: 'flex', fontSize: width * .25, fontWeight: 700, color: '#a6e7ff' }}>VC</div>
        </div>
      </div>
    ),
    { width, height: width },
  )
}
