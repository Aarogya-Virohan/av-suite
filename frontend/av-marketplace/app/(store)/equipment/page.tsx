import type { Metadata } from 'next';
import { EquipmentGrid } from '../../../components/store/Equipment';
import { equipment, image } from '../../../data/store';

export const metadata: Metadata = { title: 'Equipment', description: 'Beds, machines, bands and new inventions for physiotherapy clinics.' };

export default function EquipmentPage() {
  return (
    <main>
      <section className="eh"><img src={image('kit')} alt="" /><h1>Equipment</h1><p>Everything for the treatment room, from a roll of band to a powered bed.</p></section>
      <section className="w end"><EquipmentGrid products={equipment} /></section>
    </main>
  );
}
