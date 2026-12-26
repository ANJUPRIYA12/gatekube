import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The site is static apart from calls to the API (NEXT_PUBLIC_API_URL) made in the browser.
  poweredByHeader: false,
};

export default nextConfig;
