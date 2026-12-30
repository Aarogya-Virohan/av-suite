// @vitest-environment jsdom
import { act, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { trend } from './fixtures';
import './harness';
import { TrendChart } from '@/components/screening/TrendChart';
import { Shell } from '@/components/screening/public';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);
afterEach(() => vi.unstubAllGlobals());

it('LIVE-E9, SC-08: band names are beside a wide chart and below a narrow one, once', () => {
  let resize: (w: number) => void = () => {};
  vi.stubGlobal('ResizeObserver', class {
    constructor(cb: (e: { contentRect: { width: number } }[]) => void) {
      resize = (w) => cb([{ contentRect: { width: w } }]);
    }
    observe() {}
    disconnect() {}
  });
  render(<TrendChart series={trend().series[0]} />);
  expect(screen.queryByRole('list', { name: 'Score levels' })).toBeNull();
  expect(screen.getByText(/None-minimal \(0-4\)/)).toBeInTheDocument();
  act(() => resize(290));
  const levels = screen.getByRole('list', { name: 'Score levels' });
  expect(within(levels).getAllByRole('listitem').map((l) => l.textContent)).toEqual(['Mild (5-9)', 'None-minimal (0-4)']);
  expect(screen.getAllByText(/None-minimal \(0-4\)/)).toHaveLength(1);
});

it('SC-09: the clinic name in the header of a patient page is never cut', () => {
  render(<Shell clinic="Sri Venkateswara Physiotherapy and Rehabilitation Centre">x</Shell>);
  expect(screen.getByText(/^Sri Venkateswara/)).not.toHaveClass('truncate');
});
