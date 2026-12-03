/** One name per tool (D1). Same file in the three tool apps. */
export const TOOL_NAMES = {
  exercises: 'Exercise Library',
  posture: 'Posture Analysis',
  screening: 'Psychosocial Screening',
} as const;

/** Browser tab title: "<Tool> · AV Suite". */
export function tabTitle(name: string): string {
  return `${name} · AV Suite`;
}
