/** @type {import('next').NextConfig} */
// where /api and /images go when Next.js itself proxies them (dev). In production Caddy routes
// them straight to the backend (deploy/Caddyfile).
const backend = process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000";

const nextConfig = {
  reactStrictMode: true,
  output: "standalone", // self-contained server for the Docker image
  poweredByHeader: false,
  experimental: {
    // LLM curation of outfits can take 30s+; the dev proxy's default is 30s
    proxyTimeout: 120000,
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backend}/api/:path*`,
      },
      {
        source: "/images/:path*",
        destination: `${backend}/images/:path*`,
      },
    ];
  },
};

export default nextConfig;
