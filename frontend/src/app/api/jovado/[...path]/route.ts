import { NextRequest } from "next/server";

// Browser code talks only to this same-origin bridge. The Python API can move
// between local ports (for example because Upstox keeps its OAuth callback on
// 8020) without leaving a stale port baked into an already-open browser tab.
// The address below is server-only; it is never exposed to client bundles.
const BACKEND_BASE_URL = process.env.API_INTERNAL_BASE_URL ?? "http://localhost:8021";

const FORWARDED_HEADERS = ["accept", "content-type", "authorization"];
const RESPONSE_HEADERS = ["content-type", "content-disposition", "cache-control", "location"];

async function forward(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const host = request.headers.get("host")?.split(":")[0];
  const localHost = host === "localhost" || host === "127.0.0.1";
  if (!localHost || (request.headers.get("sec-fetch-site") === "cross-site" && request.method !== "GET")) {
    return Response.json({ detail: "Cross-site writes are disabled." }, { status: 403 });
  }
  // Client helpers already pass paths beginning with /api/ (for example
  // /api/research/indices), so preserve that path exactly rather than adding
  // a second /api segment here.
  const upstream = new URL(`/${path.map(encodeURIComponent).join("/")}`, BACKEND_BASE_URL);
  upstream.search = request.nextUrl.search;

  const headers = new Headers();
  const bridgeToken = process.env.TRADON_API_BRIDGE_TOKEN;
  if (bridgeToken) headers.set("x-tradon-api-bridge", bridgeToken);
  for (const header of FORWARDED_HEADERS) {
    const value = request.headers.get(header);
    if (value) headers.set(header, value);
  }

  if (path.join("/") === "api/upstox/callback") {
    const cookie = request.headers.get("cookie");
    if (cookie) headers.set("cookie", cookie);
  }
  const method = request.method;
  const response = await fetch(upstream, {
    method,
    headers,
    body: method === "GET" || method === "HEAD" ? undefined : await request.arrayBuffer(),
    cache: "no-store",
    redirect: "manual",
  });

  const responseHeaders = new Headers();
  for (const header of RESPONSE_HEADERS) {
    const value = response.headers.get(header);
    if (value) responseHeaders.set(header, value);
  }
  for (const cookie of response.headers.getSetCookie()) responseHeaders.append("set-cookie", cookie);
  const body = [204, 205, 304].includes(response.status) ? null : response.body;
  return new Response(body, { status: response.status, headers: responseHeaders });
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const PATCH = forward;
export const DELETE = forward;
