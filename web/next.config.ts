import type { NextConfig } from "next";

// Optional same-origin proxy: with API_PROXY_TARGET=https://<api host> at build time and
// NEXT_PUBLIC_API_URL=/api, the browser calls /api/ask on this site and the host forwards it
// to the API, so the API needs no CORS headers. Without it, NEXT_PUBLIC_API_URL must be the
// API's full URL and the API must allow this site's origin (CORS).
const proxyTarget = process.env.API_PROXY_TARGET?.replace(/\/+$/, "");

// Only the endpoints the site uses are forwarded (security review: not /metrics, /docs, ...).
const PROXIED = ["ask", "search", "healthz"];

// Basic hardening headers for every page (security review SEC-11).
const SECURITY_HEADERS = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async rewrites() {
    return proxyTarget
      ? PROXIED.map((p) => ({ source: `/api/${p}`, destination: `${proxyTarget}/${p}` }))
      : [];
  },
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
};

export default nextConfig;
