import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('../../lib/api-client', () => ({ apiClient: { get: vi.fn() } }));

import { apiClient } from '../../lib/api-client';
import { useAuthStore } from '../../store';
import { CommandBar } from './CommandBar';

const get = vi.mocked(apiClient.get);
const patient = { id: 'p1', first_name: 'Asha', last_name: 'Rao', phone: '+919811111111', status: 'active' };
const answer = (...data: unknown[]) => ({ data: { data, meta: { total: data.length } } }) as never;
const NONE = 'No patients match this search.';

function openAndType(text: string) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><CommandBar /></QueryClientProvider>);
  fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
  fireEvent.change(screen.getByRole('textbox'), { target: { value: text } });
}

beforeEach(() => {
  get.mockReset();
  useAuthStore.setState({ isAuthenticated: true, role: 'front_desk', capabilities: { 'patients.view': 'all' } } as never);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it('a failed search says so and can be tried again', async () => {
  get.mockRejectedValue(new Error('x'));
  openAndType('asha');
  expect(await screen.findByText('Could not load patients.')).toBeTruthy();
  expect(screen.queryByText(NONE)).toBeNull();
  expect(document.body.textContent).not.toContain('Patients (0)');
  get.mockResolvedValue(answer(patient));
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByText(/Asha\s+Rao/)).toBeTruthy();
  expect(screen.queryByText('Could not load patients.')).toBeNull();
});

it('says the same when the device is offline', async () => {
  const { onlineManager } = await import('@tanstack/react-query');
  onlineManager.setOnline(false);
  openAndType('asha');
  expect(await screen.findByText('Could not load patients.')).toBeTruthy();
  get.mockResolvedValue(answer(patient));
  onlineManager.setOnline(true);
  expect(await screen.findByText(/Asha\s+Rao/)).toBeTruthy();
});

it('the empty text comes only after a real answer', async () => {
  let give!: (v: never) => void;
  get.mockImplementation(() => new Promise((r) => { give = r as never; }));
  openAndType('zzz');
  expect(screen.getByText('Searching...')).toBeTruthy();
  give(answer());
  expect(await screen.findByText(NONE)).toBeTruthy();
});

it('nobody without access to patients sees the message or sends the request', () => {
  useAuthStore.setState({ capabilities: { 'patients.view': 'none' } } as never);
  openAndType('asha');
  expect(screen.queryByText('Could not load patients.')).toBeNull();
  expect(get).not.toHaveBeenCalled();
});
