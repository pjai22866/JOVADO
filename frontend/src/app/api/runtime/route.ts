export const dynamic = "force-dynamic";

/**
 * Local launcher verification only.  It exposes a non-secret build stamp so
 * JOVADO never confuses an old but healthy Next process with the new UI.
 */
export function GET() {
  return Response.json({ runtimeStamp: process.env.JOVADO_FRONTEND_STAMP ?? null });
}
