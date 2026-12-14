import type { Metadata, Viewport } from 'next';
import '@fontsource-variable/inter';
import '@fontsource-variable/plus-jakarta-sans';
import './globals.css';
import { asset } from '../lib/hub';

export const metadata: Metadata = {
  title: 'AV Suite',
  description: 'Sign in to AV Suite and open your clinic tools',
  applicationName: 'AV Suite',
  icons: { icon: [{ url: asset('/brand/av-logo-mark.png'), type: 'image/png' }] },
};

export const viewport: Viewport = {
  themeColor: '#0b1238',
  width: 'device-width',
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
