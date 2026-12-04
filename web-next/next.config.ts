import type { NextConfig } from "next";

// The FastAPI console holds the journey, the rules and the data. This app is its face:
// every /api, /auth and /documents request is passed through to it, so the session
// cookie stays on one origin.
const backend = process.env.AGRISIM_API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/auth/:path*", destination: `${backend}/auth/:path*` },
      { source: "/documents/:path*", destination: `${backend}/documents/:path*` },
      // The older console's "Sign out" form posts here; the API clears the session.
      { source: "/logout", destination: `${backend}/logout` },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "same-origin" },
        ],
      },
    ];
  },
};

export default config;
