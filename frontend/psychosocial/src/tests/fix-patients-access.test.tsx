// @vitest-environment jsdom
import { screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { renderAs } from './harness';
import { calls, setRoutes } from './fake-api';
import { priority } from './fixtures';
import SessionsPage from '@/app/(staff)/sessions/page';
import SessionDetailPage from '@/app/(staff)/sessions/[id]/page';

vi.mock('@/lib/api', async () => await import('./fake-api'));
vi.mock('next/navigation', async () => (await import('./next-mock')).nextNavigationMock);
vi.mock('next/link', async () => (await import('./next-mock')).nextLinkMock);

const CAPS = ['screening.assign', 'screening.view', 'screening.refer'];

it('S-answers-direct: a result does not open by its address without Patients access', async () => {
  setRoutes({});
  renderAs(<SessionDetailPage />, CAPS);
  expect(await screen.findByText("You don't have access to patients")).toBeInTheDocument();
  expect(calls).toHaveLength(0);
});

it('S-answers-direct: To review keeps the safety alert and asks for no results', async () => {
  setRoutes({ 'GET /psychosocial/priority': [priority({ patient_name: 'Priya Priority' })] });
  renderAs(<SessionsPage />, CAPS);
  expect(await screen.findByText('Priya Priority')).toBeInTheDocument();
  expect(screen.getByText("You don't have access to patients")).toBeInTheDocument();
  expect(calls.some((c) => c.path.startsWith('/psychosocial/sessions'))).toBe(false);
});
