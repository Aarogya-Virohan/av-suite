import type { Metadata, Viewport } from 'next';
import '@fontsource-variable/inter';
import '@fontsource-variable/plus-jakarta-sans';
import './globals.css';
import { AppProviders } from '../providers/AppProviders';
import { asset } from '../lib/hub';
import { PWA_THEME_COLOR } from '../lib/pwa';

export const metadata: Metadata = {
  title: 'CRM · AV Suite',
  description: 'Healthcare CRM for Aarogya Virohan Suite',
  // D-048: the manifest link is added by app/manifest.ts. Icons carry the base path by hand.
  applicationName: 'AV Suite',
  icons: {
    icon: [{ url: asset('/pwa/icon-192.png'), sizes: '192x192', type: 'image/png' }],
    apple: [{ url: asset('/pwa/apple-touch-icon.png'), sizes: '180x180', type: 'image/png' }],
  },
  appleWebApp: { capable: true, title: 'AV Suite', statusBarStyle: 'default' },
};

export const viewport: Viewport = {
  themeColor: PWA_THEME_COLOR,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
