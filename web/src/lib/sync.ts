import 'server-only'
import { InvokeCommand, LambdaClient } from '@aws-sdk/client-lambda'
import { awsCredentialsProvider } from '@vercel/oidc-aws-credentials-provider'
import { env } from '@/lib/env'

/**
 * Runs the AWS job's live check now and waits for it (about 20-40 s): it syncs Robinhood and
 * posts to /api/ingest/live before returning. No AWS keys are stored here: the production
 * deployment's OIDC token is swapped for short-lived credentials on a role that can only invoke
 * this one function. The Robinhood token never leaves AWS.
 */

export type SyncResult = { ok: true } | { ok: false; error: 'not_configured' | 'failed' }

let client: LambdaClient | null = null

function lambda(): LambdaClient {
  client ??= new LambdaClient({
    region: env.syncRegion(),
    credentials: awsCredentialsProvider({ roleArn: env.syncRoleArn() }),
  })
  return client
}

export const isSyncConfigured = (): boolean => env.syncRoleArn().startsWith('arn:aws:iam::')

export async function runLiveSync(): Promise<SyncResult> {
  if (!isSyncConfigured()) return { ok: false, error: 'not_configured' }
  try {
    const out = await lambda().send(
      new InvokeCommand({
        FunctionName: env.syncFunctionName(),
        InvocationType: 'RequestResponse',
        Payload: new TextEncoder().encode(JSON.stringify({ mode: 'live' })),
      })
    )
    if (out.FunctionError) {
      console.error('live sync: the job failed', out.FunctionError)
      return { ok: false, error: 'failed' }
    }
    return { ok: true }
  } catch (error) {
    console.error('live sync: could not start the job', error instanceof Error ? error.name : 'unknown')
    return { ok: false, error: 'failed' }
  }
}
