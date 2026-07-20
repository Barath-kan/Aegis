const API_ORIGIN = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Next.js 14's dev-mode Fast Refresh runtime evaluates code via eval(), so a
// CSP without 'unsafe-eval' blocks hydration and the app renders but is inert.
// Production builds don't use Fast Refresh, so 'unsafe-eval' is gated onto
// NODE_ENV === "development" below and never reaches a production header.

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // ESLint is not a build dependency here; without this, `next build` in a
  // clean environment (CI, Docker) blocks on an interactive "install ESLint?"
  // prompt. TypeScript type-checking still runs and still fails the build.
  eslint: { ignoreDuringBuilds: true },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          {
            // The XSS wall that protects the httpOnly-cookie session.
            key: "Content-Security-Policy",
            value: [
              "default-src 'self'",
              `script-src 'self' 'unsafe-inline'${
                process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""
              }`, // Next.js requires inline bootstrap
              "style-src 'self' 'unsafe-inline'",
              `connect-src 'self' ${API_ORIGIN}`,
              "img-src 'self' data:",
              "frame-ancestors 'none'",
              "base-uri 'self'",
              "form-action 'self'",
            ].join("; "),
          },
        ],
      },
    ];
  },
};

export default nextConfig;
