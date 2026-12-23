import type { Metadata } from 'next';
import { EquipmentGrid } from '../../../components/store/Equipment';
import { Quiet } from '../../../components/store/Picture';
import { getEquipment } from '../../../lib/server/store-api';
import { picture } from '../../../lib/store-types';

export const metadata: Metadata = { title: 'Equipment', description: 'Beds, machines, bands and new inventions for physiotherapy clinics.' };

export default async function EquipmentPage() {
  const equipment = await getEquipment();
  return (
    <main>
      <section className="eh"><img src={picture('kit')} alt="" /><h1>Equipment</h1><p>Everything for the treatment room, from a roll of band to a powered bed.</p></section>
      <section className="w end">{equipment?.length ? <EquipmentGrid products={equipment} /> : <Quiet list={equipment} />}</section>
    </main>
  );
}
