import { ClipboardList, Dumbbell, LayoutGrid, PersonStanding, Users, type LucideIcon } from 'lucide-react';
import type { ToolKey } from '../lib/hub';

export const TOOL_ICON: Record<ToolKey, LucideIcon> = {
  crm: Users,
  exercises: Dumbbell,
  posture: PersonStanding,
  screening: ClipboardList,
};

const PRODUCT_ICON: Record<string, LucideIcon> = {
  crm: Users,
  'exercise-library': Dumbbell,
  'exercise-prescription': Dumbbell,
  'posture-tool': PersonStanding,
  'psycho-social-screening': ClipboardList,
};

export function ProductIcon({ productKey, className }: { productKey: string; className?: string }) {
  const Icon = PRODUCT_ICON[productKey];
  return Icon ? <Icon className={className} /> : <LayoutGrid className={className} />;
}

export const TILE_CLASS: Record<ToolKey, string> = {
  crm: 'tile-midnight',
  exercises: 'tile',
  posture: 'tile-teal',
  screening: 'tile',
};
