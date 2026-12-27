import type { Metadata } from 'next';
import '@fontsource-variable/plus-jakarta-sans';
import './store.css';
import { Banner } from '../../components/store/Banner';
import { CartProvider } from '../../components/store/Cart';
import { SiteFooter } from '../../components/store/SiteFooter';
import { SiteHeader } from '../../components/store/SiteHeader';
import { cartCatalogue } from '../../lib/cart';
import { getEquipment, getPrices, getSiteItems, getTools, isLaunched } from '../../lib/server/store-api';

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: { default: 'Aarogya Virohan Marketplace', template: '%s | Aarogya Virohan Marketplace' },
    description: 'Software and equipment for physiotherapy clinics.',
    // Sample content until launch, so search engines must not list the site.
    ...(await isLaunched() ? {} : { robots: { index: false, follow: false } }),
  };
}

export default async function StoreLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const [tools, equipment, siteItems, launched, prices] = await Promise.all([getTools(), getEquipment(), getSiteItems(), isLaunched(), getPrices()]);
  const banner = siteItems?.banners[0];
  return (
    <html lang="en">
      <body>
        <CartProvider catalogue={cartCatalogue(tools, equipment, prices)}>
          {banner && <Banner item={banner} />}
          <SiteHeader />
          {children}
          <SiteFooter sites={siteItems && siteItems.websites} preview={!launched} />
        </CartProvider>
      </body>
    </html>
  );
}
