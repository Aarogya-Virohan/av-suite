import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  // The earlier workspace pages: their place is /account now.
  redirects: async () => ['/platform', '/marketplace', '/marketplace/products/:slug'].map((source) => ({ source, destination: '/account', permanent: false })),
};

export default nextConfig;
