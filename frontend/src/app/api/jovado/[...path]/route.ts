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
  // Client helpers already pass paths beginning with /api/ (for example
  // /api/research/indices), so preserve that path exactly rather than adding
  // a second /api segment here.
  const upstream = new URL(`/${path.map(encodeURIComponent).join("/")}`, BACKEND_BASE_URL);
  upstream.search = request.nextUrl.search;

  const headers = new Headers();
  for (const header of FORWARDED_HEADERS) {
    const value = request.headers.get(header);
    if (value) headers.set(header, value);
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
  return new Response(await response.arrayBuffer(), { status: response.status, headers: responseHeaders });
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const PATCH = forward;
export const DELETE = forward;
