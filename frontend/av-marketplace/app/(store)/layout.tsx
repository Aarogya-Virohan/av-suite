import type { Metadata } from 'next';
import '@fontsource-variable/plus-jakarta-sans';
import './store.css';
import { CartProvider } from '../../components/store/Cart';
import { SiteFooter } from '../../components/store/SiteFooter';
import { SiteHeader } from '../../components/store/SiteHeader';

export const metadata: Metadata = {
  title: { default: 'Aarogya Virohan Marketplace', template: '%s | Aarogya Virohan Marketplace' },
  description: 'Software and equipment for physiotherapy clinics.',
  // Sample content for now. Remove at launch so search engines can list the site.
  robots: { index: false, follow: false },
};

export default function StoreLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <CartProvider>
          <SiteHeader />
          {children}
          <SiteFooter />
        </CartProvider>
      </body>
    </html>
  );
}
