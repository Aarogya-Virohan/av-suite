import type { Metadata, Viewport } from 'next';
import '@fontsource-variable/inter';
import '@fontsource-variable/plus-jakarta-sans';
import './globals.css';
import './app.css';
import { Providers } from './providers';
import { TOOL_NAMES, tabTitle } from '@/lib/tool-names';

export const metadata: Metadata = {
  title: tabTitle(TOOL_NAMES.screening),
  description: 'Psychosocial Screening for healthcare providers',
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: '#0b1238',
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
