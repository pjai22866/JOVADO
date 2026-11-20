import { NextRequest, NextResponse } from "next/server";

const BACKEND_BASE_URL = process.env.API_INTERNAL_BASE_URL ?? "http://localhost:8021";
// The optimized Next server becomes responsive before the local Python API
// has necessarily opened its routes and database connection.  A short,
// bounded wait prevents that ordinary startup race from becoming a visible
// red error in Scanner Workspace.
const BACKEND_START_RETRIES = 12;
const BACKEND_RETRY_DELAY_MS = 650;

async function forward(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const host = request.headers.get("host")?.split(":")[0];
  const localHost = host === "localhost" || host === "127.0.0.1";
  if (!localHost || (request.headers.get("sec-fetch-site") === "cross-site" && request.method !== "GET")) {
    return NextResponse.json({ detail: "Cross-site writes are disabled." }, { status: 403 });
  }
  const target = `${BACKEND_BASE_URL.replace(/\/$/, "")}/api/scan-workspace/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  // Keep binary workbook uploads intact. JSON requests use the same byte path,
  // so existing Scanner Workspace calls remain unchanged.
  const body = request.method === "GET" || request.method === "DELETE" ? undefined : await request.arrayBuffer();
  const retries = request.method === "GET" ? BACKEND_START_RETRIES : 1;
  for (let attempt = 0; attempt < retries; attempt += 1) {
    try {
      const response = await fetch(target, {
        method: request.method,
        headers: {
          ...(process.env.TRADON_API_BRIDGE_TOKEN ? { "x-tradon-api-bridge": process.env.TRADON_API_BRIDGE_TOKEN } : {}),
          ...(body ? { "Content-Type": request.headers.get("content-type") ?? "application/json" } : {}),
          ...(request.headers.get("x-jovado-filename") ? { "x-jovado-filename": request.headers.get("x-jovado-filename")! } : {}),
          ...(request.headers.get("x-jovado-portfolio-session") ? { "x-jovado-portfolio-session": request.headers.get("x-jovado-portfolio-session")! } : {}),
        },
        body,
        cache: "no-store",
      });
      // A just-started backend can briefly answer 5xx before its routes and
      // database are ready. Treat that the same as a connection race instead
      // of immediately showing a red failure panel to the user.
      if (response.status >= 500 && attempt < retries - 1) {
        await new Promise((resolve) => setTimeout(resolve, BACKEND_RETRY_DELAY_MS));
        continue;
      }
      const responseBody = [204, 205, 304].includes(response.status) ? null : await response.text();
      return new NextResponse(responseBody, {
        status: response.status,
        headers: {
          "Content-Type": response.headers.get("content-type") ?? "application/json",
        },
      });
    } catch {
      if (attempt < retries - 1) await new Promise((resolve) => setTimeout(resolve, BACKEND_RETRY_DELAY_MS));
    }
  }
  return NextResponse.json({ detail: "Scanner Workspace is unavailable. Check that TradON has finished starting, then use Try again." }, { status: 503 });
}

export const GET = forward;
export const POST = forward;
export const DELETE = forward;
export const PUT = forward;
