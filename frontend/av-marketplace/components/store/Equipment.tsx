'use client';

import { useRef, useState } from 'react';
import { productCartItem } from '../../lib/cart';
import type { StoreProduct } from '../../lib/store-types';
import { AddButton } from './Cart';
import { Picture } from './Picture';

function ProductCard({ product }: { product: StoreProduct }) {
  return (
    <article className="p">
      <i><Picture image={product.image} alt={product.image?.alt || product.name} loading="lazy" /></i>
      <div><small>{product.category}</small><h3>{product.name}</h3><span>Price at launch<AddButton item={productCartItem(product)} quiet /></span></div>
    </article>
  );
}

const Arrow = ({ d }: { d: string }) => <svg viewBox="0 0 18 18" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>;

export function EquipmentRail({ products, children }: { products: StoreProduct[]; children: React.ReactNode }) {
  const rail = useRef<HTMLDivElement>(null);
  const move = (direction: number) => rail.current?.scrollBy({ left: direction * 342, behavior: 'smooth' });
  return (
    <>
      <div className="w top">
        <div><h2>Equipment, chosen by physios</h2><p className="lead">Beds, machines, bands and new inventions for your treatment room.</p></div>
        <div className="ar">
          <button type="button" className="b b2" onClick={() => move(-1)} aria-label="Previous products"><Arrow d="M11 3 5 9l6 6" /></button>
          <button type="button" className="b b2" onClick={() => move(1)} aria-label="Next products"><Arrow d="m7 3 6 6-6 6" /></button>
          {children}
        </div>
      </div>
      <div className="rail" ref={rail} tabIndex={0} role="region" aria-label="Equipment">{products.map((product) => <ProductCard key={product.slug} product={product} />)}</div>
    </>
  );
}

export function EquipmentGrid({ products }: { products: StoreProduct[] }) {
  const [category, setCategory] = useState('All');
  const [brand, setBrand] = useState('All brands');
  const categories = ['All', ...new Set(products.map((product) => product.category).filter(Boolean))];
  const brands = ['All brands', ...new Set(products.map((product) => product.brand).filter(Boolean))];
  const shown = products.filter((product) => (category === 'All' || product.category === category) && (brand === 'All brands' || product.brand === brand));
  return (
    <>
      <div className="fb">
        <div className="cats" role="group" aria-label="Category">{categories.map((name) => <button type="button" key={name} aria-pressed={name === category} onClick={() => setCategory(name)}>{name}</button>)}</div>
        <label>Brand <select value={brand} onChange={(event) => setBrand(event.target.value)}>{brands.map((name) => <option key={name}>{name}</option>)}</select></label>
      </div>
      <div className="grid">{shown.map((product) => <ProductCard key={product.slug} product={product} />)}</div>
      {shown.length === 0 && <p className="none">Nothing here for this brand yet. Choose All brands to see more.</p>}
    </>
  );
}
