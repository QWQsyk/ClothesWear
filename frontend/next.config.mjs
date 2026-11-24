/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  experimental: {
    // LLM curation of outfits can take 30s+; the dev proxy's default is 30s
    proxyTimeout: 120000,
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "http://127.0.0.1:8000/api/:path*",
      },
      {
        source: "/images/:path*",
        destination: "http://127.0.0.1:8000/images/:path*",
      },
    ];
  },
};

export default nextConfig;
