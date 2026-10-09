import { NextRequest, NextResponse } from "next/server";

const WORKSPACE_API = "http://localhost:8021/api/scan-workspace";

async function forward(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const target = `${WORKSPACE_API}/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  // Keep binary workbook uploads intact. JSON requests use the same byte path,
  // so existing Scanner Workspace calls remain unchanged.
  const body = request.method === "GET" || request.method === "DELETE" ? undefined : await request.arrayBuffer();
  try {
    const response = await fetch(target, {
      method: request.method,
      headers: {
        ...(body ? { "Content-Type": request.headers.get("content-type") ?? "application/json" } : {}),
        ...(request.headers.get("x-jovado-filename") ? { "x-jovado-filename": request.headers.get("x-jovado-filename")! } : {}),
        ...(request.headers.get("x-jovado-portfolio-session") ? { "x-jovado-portfolio-session": request.headers.get("x-jovado-portfolio-session")! } : {}),
      },
      body,
      cache: "no-store",
    });
    const responseBody = await response.text();
    return new NextResponse(responseBody, {
      status: response.status,
      headers: { "Content-Type": response.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return NextResponse.json({ detail: "Scanner Workspace service is starting. Please retry in a moment." }, { status: 503 });
  }
}

export const GET = forward;
export const POST = forward;
export const DELETE = forward;
