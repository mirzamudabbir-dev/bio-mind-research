/**
 * BioMind Cloudflare Worker — edge gateway & queue producer ONLY.
 *
 * Hard constraints:
 * - NO PyTorch, Transformers, DNABERT-2, Qwen, or heavy model inference here.
 * - NO Redis, NO Celery.
 * - Publishes small ID-only messages to Cloudflare Queues (`research-jobs`)
 *   ONLY when FastAPI has not already published the message itself.
 * - Forwards Authorization (Supabase JWT) cleanly on all /api/v1/* routes.
 */

export interface Env {
  RESEARCH_QUEUE: Queue<ResearchQueueMessage>;
  DOCS_BUCKET: R2Bucket;
  FASTAPI_ORIGIN: string;
  ALLOWED_ORIGIN?: string;
}

interface ResearchQueueMessage {
  job_id: string;
  research_id: string;
  job_type: "research" | "literature_ingest";
  input_type?: string;
}

const CORS_METHODS = "GET,POST,PATCH,PUT,DELETE,OPTIONS";
const CORS_HEADERS = "Authorization,Content-Type,X-Requested-With";
const UPSTREAM_TIMEOUT_MS = 65_000;

function fetchWithTimeout(input: string | Request, init?: RequestInit, timeoutMs = UPSTREAM_TIMEOUT_MS): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  return fetch(input, { ...(init ?? {}), signal: controller.signal }).finally(() =>
    clearTimeout(timer),
  );
}

function resolveCorsOrigin(request: Request, env: Env): string {
  const reqOrigin = request.headers.get("origin") ?? "";
  const configured = (env.ALLOWED_ORIGIN ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  if (configured.includes("*")) return "*";
  if (reqOrigin && configured.includes(reqOrigin)) return reqOrigin;
  return configured[0] ?? "http://localhost:5173";
}

function corsHeaders(request: Request, env: Env): Record<string, string> {
  return {
    "access-control-allow-origin": resolveCorsOrigin(request, env),
    "access-control-allow-methods": CORS_METHODS,
    "access-control-allow-headers": CORS_HEADERS,
    "access-control-max-age": "86400",
    vary: "Origin",
  };
}

function jsonResponse(
  body: unknown,
  status: number,
  request: Request,
  env: Env,
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      ...corsHeaders(request, env),
    },
  });
}

function isOriginConfigured(origin: string): boolean {
  const trimmed = (origin ?? "").trim();
  return Boolean(trimmed) && !trimmed.includes("your-fastapi-host.example.com");
}

function withCors(resp: Response, request: Request, env: Env): Response {
  const headers = new Headers(resp.headers);
  for (const [k, v] of Object.entries(corsHeaders(request, env))) {
    headers.set(k, v);
  }
  return new Response(resp.body, {
    status: resp.status,
    statusText: resp.statusText,
    headers,
  });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    // Handle browser CORS preflight.
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: corsHeaders(request, env),
      });
    }

    if (request.method === "GET" && url.pathname === "/health") {
      return jsonResponse(
        {
          status: "ok",
          runtime: "cloudflare-worker-edge",
          fastapi_configured: isOriginConfigured(env.FASTAPI_ORIGIN),
          redis: false,
          celery: false,
        },
        200,
        request,
        env,
      );
    }

    if (
      (url.pathname.startsWith("/api/v1/") || url.pathname === "/ready") &&
      !isOriginConfigured(env.FASTAPI_ORIGIN)
    ) {
      return jsonResponse(
        {
          error: "FASTAPI_ORIGIN is not configured yet on biomind-edge-gateway.",
        },
        503,
        request,
        env,
      );
    }

    // Submit a research job: forward Authorization header, avoid double queue publish.
    if (request.method === "POST" && url.pathname === "/api/v1/research") {
      let body: unknown;
      try {
        body = await request.json();
      } catch {
        return jsonResponse(
          { error: "Request body must be valid JSON." },
          400,
          request,
          env,
        );
      }

      if (!body || typeof body !== "object" || !("input_type" in body)) {
        return jsonResponse(
          { error: "Missing required field 'input_type'." },
          400,
          request,
          env,
        );
      }

      const forwardHeaders = new Headers({
        "content-type": "application/json",
      });
      const authHeader = request.headers.get("authorization");
      if (authHeader) {
        forwardHeaders.set("authorization", authHeader);
      }

      let apiResp: Response;
      try {
        apiResp = await fetchWithTimeout(`${env.FASTAPI_ORIGIN.replace(/\/$/, "")}/api/v1/research`, {
          method: "POST",
          headers: forwardHeaders,
          body: JSON.stringify(body),
        });
      } catch (err) {
        console.log(
          JSON.stringify({
            event: "fastapi_upstream_error",
            path: url.pathname,
            message: err instanceof Error ? err.message : String(err),
          }),
        );
        const isTimeout = err instanceof Error && err.name === "AbortError";
        return jsonResponse(
          { error: isTimeout ? "FastAPI backend timed out." : "Could not reach FastAPI backend." },
          isTimeout ? 504 : 502,
          request,
          env,
        );
      }

      const apiData = (await apiResp.json()) as Record<string, unknown>;
      if (!apiResp.ok) {
        return jsonResponse(apiData, apiResp.status, request, env);
      }

      const jobId = String(apiData.job_id ?? "");
      const researchId = String(apiData.research_id ?? "");
      if (!jobId || !researchId) {
        return jsonResponse(
          { error: "FastAPI did not return job_id and research_id." },
          502,
          request,
          env,
        );
      }

      // Avoid double-enqueue when FastAPI already published directly to research-jobs.
      let queuePublished = Boolean(apiData.queue_published);
      if (!queuePublished) {
        const message: ResearchQueueMessage = {
          job_id: jobId,
          research_id: researchId,
          job_type: "research",
          input_type: String((body as Record<string, unknown>).input_type ?? ""),
        };
        await env.RESEARCH_QUEUE.send(message);
        queuePublished = true;
      }

      return jsonResponse(
        {
          ...apiData,
          research_id: researchId,
          job_id: jobId,
          status: String(apiData.status ?? "queued"),
          queue_published: queuePublished,
        },
        202,
        request,
        env,
      );
    }

    // Streaming proxy for all other /api/v1/* endpoints (preserves Authorization & multipart uploads).
    if (url.pathname.startsWith("/api/v1/") || url.pathname === "/ready") {
      const target = new URL(
        url.pathname + url.search,
        env.FASTAPI_ORIGIN.replace(/\/$/, ""),
      );
      const proxyHeaders = new Headers(request.headers);
      proxyHeaders.delete("host");
      const proxyReq = new Request(target.toString(), {
        method: request.method,
        headers: proxyHeaders,
        body: request.method === "GET" || request.method === "HEAD" ? null : request.body,
      });
      try {
        const timeoutMs = url.pathname === "/api/v1/literature/search" ? 95_000 : UPSTREAM_TIMEOUT_MS;
        const upstream = await fetchWithTimeout(proxyReq, undefined, timeoutMs);
        return withCors(upstream, request, env);
      } catch (err) {
        console.log(
          JSON.stringify({
            event: "fastapi_proxy_error",
            path: url.pathname,
            message: err instanceof Error ? err.message : String(err),
          }),
        );
        const isTimeout = err instanceof Error && err.name === "AbortError";
        return jsonResponse(
          { error: isTimeout ? "FastAPI backend timed out." : "Could not reach FastAPI backend." },
          isTimeout ? 504 : 502,
          request,
          env,
        );
      }
    }

    return jsonResponse({ error: "Not found." }, 404, request, env);
  },
};
