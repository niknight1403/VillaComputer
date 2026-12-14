'use client'

import { Heading, Label, Stack, Text } from '@primer/react'

const controls = [
  { name: 'Authenticated compute workers', value: '0 verified', status: 'BLOCKED' },
  { name: 'Live LLM inference routes', value: '0 configured', status: 'NOT CONFIGURED' },
  { name: 'Durable job execution', value: 'Not available', status: 'SIMULATED IN BACKUP' },
  { name: 'Production release gate', value: 'Release blocked', status: 'BLOCKED' },
]

const findings = [
  {
    title: 'Demo administrator authentication',
    detail: 'The backup created a hard-coded demo admin and the Android client automatically retried demo login after HTTP 401.',
    label: 'CRITICAL',
  },
  {
    title: 'Fabricated operational state',
    detail: 'Seed records and API actions reported GPU telemetry, jobs, checkpoints, runner tokens and LLM routing without real workers or providers.',
    label: 'CRITICAL',
  },
  {
    title: 'Production data boundary unverified',
    detail: 'The provided Nginx file is a static template; it does not establish the effective production rules protecting SQLite and backup files.',
    label: 'BLOCKED',
  },
]

export default function Page() {
  return (
    <main style={{ maxWidth: 1120, margin: '0 auto', padding: 'var(--base-size-24) var(--base-size-16) var(--base-size-48)' }}>
      <Stack direction="vertical" gap="spacious">
        <header>
          <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
            <Text size="small" weight="semibold" style={{ color: 'var(--fgColor-muted)' }}>VILLACOMPUTER / ENGINEERING CONTROL PLANE</Text>
            <Label variant="attention">AUDIT MODE</Label>
          </Stack>
          <Heading as="h1" variant="large" style={{ marginTop: 'var(--base-size-16)' }}>Quantum Compute Infinity</Heading>
          <Text size="medium" style={{ color: 'var(--fgColor-muted)', display: 'block', marginTop: 'var(--base-size-8)', maxWidth: 720 }}>
            Status derived from the uploaded source archive, not a live connection. Unverified services are shown as blocked or not configured; no hardware or inference results are simulated here.
          </Text>
        </header>

        <section aria-labelledby="release-gate">
          <Stack direction="vertical" gap="normal" style={{ border: 'var(--borderWidth-thin) solid var(--borderColor-attention-emphasis)', padding: 'var(--base-size-16)', background: 'var(--bgColor-muted)' }}>
            <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
              <Heading as="h2" variant="medium" id="release-gate">Release gate</Heading>
              <Label variant="danger">BLOCKED</Label>
            </Stack>
            <Text style={{ color: 'var(--fgColor-muted)' }}>
              The archive identifies Android 1.0 (versionCode 1). A 2.0 release is not supportable until authentication, runtime truthfulness, worker integrations, deployment protections and required tests are verified.
            </Text>
          </Stack>
        </section>

        <section aria-label="Verified service status">
          <Stack direction="vertical" gap="normal">
            <Heading as="h2" variant="medium">Service status</Heading>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 230px), 1fr))', gap: 'var(--base-size-12)' }}>
              {controls.map((control) => (
                <Stack key={control.name} direction="vertical" gap="condensed" style={{ border: 'var(--borderWidth-thin) solid var(--borderColor-default)', padding: 'var(--base-size-16)' }}>
                  <Text size="small" style={{ color: 'var(--fgColor-muted)' }}>{control.name}</Text>
                  <Heading as="h3" variant="small">{control.value}</Heading>
                  <Text size="small" weight="semibold">{control.status}</Text>
                </Stack>
              ))}
            </div>
          </Stack>
        </section>

        <section id="audit" aria-labelledby="audit-findings">
          <Stack direction="vertical" gap="normal">
            <Heading as="h2" variant="medium" id="audit-findings">Priority findings</Heading>
            {findings.map((finding) => (
              <Stack key={finding.title} direction="vertical" gap="condensed" style={{ borderBlockStart: 'var(--borderWidth-thin) solid var(--borderColor-default)', paddingBlock: 'var(--base-size-12)' }}>
                <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
                  <Heading as="h3" variant="small">{finding.title}</Heading>
                  <Label variant="danger">{finding.label}</Label>
                </Stack>
                <Text style={{ color: 'var(--fgColor-muted)' }}>{finding.detail}</Text>
              </Stack>
            ))}
          </Stack>
        </section>

        <footer style={{ borderBlockStart: 'var(--borderWidth-thin) solid var(--borderColor-default)', paddingBlockStart: 'var(--base-size-16)' }}>
          <Text size="small" style={{ color: 'var(--fgColor-muted)' }}>Source review: VillaComputer-Backup.zip · 2026-12-14 · Deployment, external credentials and live workers were not accessed.</Text>
        </footer>
      </Stack>
    </main>
  )
}
