import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AssistantChat } from './components/AssistantChat';
import AssistantPage from '../../app/(dashboard)/assistant/page';
import HomePage from '../../app/home/page';
import { SidebarNavigation } from '../../components/layout/SidebarNavigation';
import {
  ASSISTANT_DISCLAIMER,
  ASSISTANT_MESSAGES,
  assistantAccessState,
  assistantMessageLength,
  mapAssistantError,
  parseAssistantAnswer,
  validateAssistantDateRange,
} from './api';
import { useAuthStore, useUiStore } from '../../store';
import type { UserRole } from '../../types/api';

const mockPost = vi.fn();
const mockGet = vi.fn();

vi.mock('next/navigation', () => ({
  usePathname: () => '/assistant',
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock('../../lib/api-client', () => ({
  apiClient: {
    post: (...args: unknown[]) => mockPost(...args),
    get: (...args: unknown[]) => mockGet(...args),
  },
}));

vi.mock('../../components/auth/AuthGuard', () => ({
  AuthGuard: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock('../../components/layout/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div data-testid="app-shell">{children}</div>,
}));

const statusRequests = () => mockGet.mock.calls.filter(([url]) => String(url).includes('/aether/status'));

/** Everything answers as usual, only the assistant status request fails. */
function failStatusRequest() {
  const answer = mockGet.getMockImplementation()!;
  mockGet.mockImplementation((url: unknown) =>
    String(url).includes('/aether/status') ? Promise.reject(new Error('status unavailable')) : answer(url),
  );
}

/** Waits until the plan is known and the status request has failed. */
async function statusFailed(client: QueryClient) {
  await waitFor(() => {
    expect(client.getQueryState(['hub', 'enabled-products'])?.status).toBe('success');
    expect(client.getQueryState(['aether-status', useAuthStore.getState().clinicId])?.status).toBe('error');
  });
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function renderWithQuery(node: React.ReactNode, client = newClient()) {
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(() => {
  mockPost.mockReset();
  mockGet.mockReset();
  mockGet.mockImplementation((url) => {
    const u = String(url);
    if (u.includes('/aether/status')) {
      return Promise.resolve({ data: { available: true, max_question_characters: 1000 } });
    }
    if (u.includes('/marketplace/installed')) {
      return Promise.resolve({ data: [{ product_key: 'crm', status: 'enabled', is_effective: true }] });
    }
    if (u.includes('/marketplace/products')) {
      return Promise.resolve({ data: [] });
    }
    if (u.includes('/subscriptions/public/tool-prices')) {
      return Promise.resolve({ data: [] });
    }
    return Promise.resolve({
      data: {
        data: [{ product_key: 'crm', status: 'enabled', is_effective: true }],
      },
    });
  });
  useAuthStore.setState({
    isAuthenticated: true,
    role: 'admin',
    capabilities: { 'patients.view': 'all', 'appointments.view': 'all', 'settings.view': 'all' },
  });
  useUiStore.setState({ isSidebarOpen: true });
});

afterEach(() => {
  cleanup();
});

describe('Assistant helpers and contract parsing', () => {
  it('extracts verified PubMed source links, normalizes CRLF, and strips the trailing disclaimer', () => {
    const raw = [
      'Here is a brief summary of rehabilitation findings.',
      '',
      'PubMed research results:',
      '- Exercise therapy for low back pain (PMID: 12345678) — https://pubmed.ncbi.nlm.nih.gov/12345678/',
      '- Clinical trial without identifier (PMID unavailable; PubMed link omitted.)',
      '',
      ASSISTANT_DISCLAIMER,
    ].join('\r\n');

    const parsed = parseAssistantAnswer(raw, '');
    expect(parsed.text).toBe('Here is a brief summary of rehabilitation findings.');
    expect(parsed.sources).toEqual([
      {
        title: 'Exercise therapy for low back pain',
        url: 'https://pubmed.ncbi.nlm.nih.gov/12345678/',
      },
      {
        title: 'Clinical trial without identifier',
        url: null,
        note: 'PMID unavailable; PubMed link omitted.',
      },
    ]);
  });

  it('rejects non-HTTPS or credentialed source URLs', () => {
    const parsed = parseAssistantAnswer(
      [
        'Summary.',
        '',
        'PubMed research results:',
        '- Unsafe link (PMID: 12345678) — https://user:pass@example.com/paper',
        '',
        ASSISTANT_DISCLAIMER,
      ].join('\n'),
      ASSISTANT_DISCLAIMER,
    );
    expect(parsed.sources).toEqual([{ title: 'Unsafe link', url: null }]);
  });

  it('requires both an explicit permission grant and explicit Aether availability', () => {
    for (const role of ['admin', 'therapist', 'front_desk'] as UserRole[]) {
      useAuthStore.setState({ role });
      expect(assistantAccessState({ 'assistant.use': 'all' }, true)).toBe('available');
      expect(assistantAccessState({ 'assistant.use': 'own' }, true)).toBe('available');
      expect(assistantAccessState({ 'assistant.use': 'all' }, false)).toBe('unavailable');
      expect(assistantAccessState({ 'assistant.use': 'all' }, null)).toBe('unavailable');
      expect(assistantAccessState({ 'assistant.use': 'all' })).toBe('unavailable');
      expect(assistantAccessState({ 'assistant.use': 'none' }, true)).toBe('no_access');
    }

    expect(assistantAccessState({}, true)).toBe('no_access');
    expect(assistantAccessState(null, true)).toBe('no_access');
  });

  it('counts Unicode code points against the backend-supported message limit', () => {
    expect(assistantMessageLength('नमस्ते')).toBe(Array.from('नमस्ते').length);
    expect(assistantMessageLength('😀')).toBe(1);
    expect(assistantMessageLength('न'.repeat(1001))).toBe(1001);
    expect(assistantMessageLength('Hello world!')).toBe(12);
  });

  it('enforces exactly 1000 characters for English input', () => {
    expect(assistantMessageLength('a'.repeat(1000))).toBe(1000);
    expect(assistantMessageLength('a'.repeat(1001))).toBe(1001);
  });

  it('enforces exactly 1000 characters for Hindi input', () => {
    expect(assistantMessageLength('न'.repeat(1000))).toBe(1000);
    expect(assistantMessageLength('न'.repeat(1001))).toBe(1001);
  });

  it('normalizes simple and unsupported Markdown without rendering HTML', () => {
    expect(parseAssistantAnswer('**Important** and *helpful*.').text).toBe('Important and helpful.');
    expect(parseAssistantAnswer('### Heading\n- item\n~~removed~~\n[label](https://example.test)')).toEqual({
      text: 'Heading\n• item\nremoved\nlabel (https://example.test)',
      sources: [],
    });
    expect(parseAssistantAnswer('<img src=x onerror=alert(1)>**Safe**').text).toBe('Safe');
  });

  it('maps 413, busy, 503, 429 usage limit, 403, and failures to clinic-safe messages', () => {
    expect(mapAssistantError({ response: { status: 413, data: { detail: 'request too large' } } })).toEqual({
      kind: 'too_long',
      message: ASSISTANT_MESSAGES.tooLong,
    });
    expect(mapAssistantError({ response: { status: 503, data: { detail: 'Assistant is busy' } } })).toEqual({
      kind: 'busy',
      message: ASSISTANT_MESSAGES.busy,
    });
    expect(
      mapAssistantError({
        response: { status: 503, data: { detail: 'Aether provider_key invalid stacktrace' } },
      }),
    ).toEqual({ kind: 'disabled', message: ASSISTANT_MESSAGES.disabled });

    expect(
      mapAssistantError({
        response: {
          status: 429,
          data: { detail: 'The clinic assistant usage limit has been reached.' },
        },
      }),
    ).toEqual({ kind: 'usage_limit', message: ASSISTANT_MESSAGES.usageLimit });

    expect(
      mapAssistantError({
        response: {
          status: 429,
          data: { detail: 'The clinic assistant daily question limit has been reached.' },
        },
      }),
    ).toEqual({ kind: 'usage_limit', message: ASSISTANT_MESSAGES.usageLimit });

    expect(
      mapAssistantError({
        response: { status: 403, data: { detail: 'Missing required capability: assistant.use' } },
      }),
    ).toEqual({ kind: 'no_access', message: ASSISTANT_MESSAGES.noAccess });

    expect(mapAssistantError(new Error('ECONNRESET internal-host:8000'))).toEqual({
      kind: 'network',
      message: ASSISTANT_MESSAGES.failure,
    });

    expect(
      mapAssistantError({
        response: { status: 400, data: { detail: 'Conversation history token is invalid or expired.' } },
      }),
    ).toEqual({
      kind: 'session_expired',
      message: ASSISTANT_MESSAGES.sessionExpired,
      resetConversationRequired: true,
    });
  });

  it.each([
    ['ASSISTANT_BUSY', 'busy', ASSISTANT_MESSAGES.busy],
    ['ASSISTANT_UNAVAILABLE', 'disabled', ASSISTANT_MESSAGES.disabled],
    ['RATE_LIMITED', 'rate_limit', ASSISTANT_MESSAGES.rateLimit],
  ])('maps the code %s without reading the text', (code, kind, message) => {
    const response = { status: 500, data: { detail: 'Some other wording' } };
    expect(mapAssistantError({ response }).kind).toBe('network'); // the text alone says nothing
    expect(mapAssistantError({ response, apiErrorCode: code })).toEqual({ kind, message });
  });

  it('validates inclusive calendar date ranges with a 31-day maximum', () => {
    expect(validateAssistantDateRange('2026-12-01', '2026-12-01')).toBeNull();
    expect(validateAssistantDateRange('2026-12-01', '2026-12-31')).toBeNull();
    expect(validateAssistantDateRange('2026-12-01', '2027-01-01')).toBe(
      'Please choose a date range of 31 days or fewer.',
    );
    expect(validateAssistantDateRange('2026-12-20', '2026-12-10')).toBe(
      'The end date must be on or after the start date.',
    );
    expect(validateAssistantDateRange('2026-02-30', '2026-03-01')).toBe(
      'Please choose valid dates.',
    );
  });
});

describe('Opening the assistant from the CRM hub and sidebar', () => {
  it.each(['admin', 'therapist', 'front_desk'] as UserRole[])(
    '%s cannot see the home tile or sidebar link when availability is missing',
    async (role) => {
      useAuthStore.setState({
        role,
        capabilities: { 'assistant.use': 'all', 'patients.view': 'all', 'settings.view': 'all' },
      });
      failStatusRequest();
      const homeClient = newClient();
      renderWithQuery(<HomePage />, homeClient);
      await statusFailed(homeClient);
      expect(document.querySelector('[data-tool="assistant"]')).toBeNull();
      const sidebarClient = newClient();
      renderWithQuery(<SidebarNavigation />, sidebarClient);
      await statusFailed(sidebarClient);
      expect(screen.queryByRole('link', { name: 'Assistant' })).toBeNull();
    },
  );

  it.each<Record<string, string>>([{}, { 'assistant.use': 'none' }])('asks for no status without assistant.use: %o', async (grant) => {
    useAuthStore.setState({ capabilities: { 'patients.view': 'all', 'settings.view': 'all', ...grant } });
    const client = newClient();
    renderWithQuery(
      <>
        <SidebarNavigation />
        <HomePage />
        <AssistantPage />
        <AssistantChat />
      </>,
      client,
    );
    await waitFor(() => {
      expect(client.getQueryState(['hub', 'enabled-products'])?.status).toBe('success');
    });
    expect(statusRequests()).toHaveLength(0);
  });

  it('asks for the status once when the sidebar and the page share one QueryClient', async () => {
    useAuthStore.setState({
      capabilities: { 'assistant.use': 'all', 'patients.view': 'all', 'settings.view': 'all' },
    });
    const client = newClient();
    const shell = (
      <>
        <SidebarNavigation />
        <AssistantPage />
      </>
    );
    const first = renderWithQuery(shell, client);
    expect(await screen.findByText('Welcome to your clinic assistant')).toBeTruthy();
    expect(await screen.findByRole('link', { name: 'Assistant' })).toBeTruthy();
    expect(statusRequests()).toHaveLength(1);

    // The shell mounts again on every page: the known answer is used.
    first.unmount();
    renderWithQuery(shell, client);
    expect(screen.getByText('Welcome to your clinic assistant')).toBeTruthy();
    expect(statusRequests()).toHaveLength(1);
  });

  it('keeps the sidebar link hidden when the status request fails', async () => {
    useAuthStore.setState({
      capabilities: { 'assistant.use': 'own', 'patients.view': 'all', 'settings.view': 'all' },
    });
    failStatusRequest();
    const client = newClient();
    renderWithQuery(<SidebarNavigation />, client);
    await statusFailed(client);
    expect(statusRequests()).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Dashboard' })).toBeTruthy();
    expect(screen.queryByRole('link', { name: 'Assistant' })).toBeNull();
  });

  it('hides the sidebar link and home tile when assistant.use is explicitly none', async () => {
    useAuthStore.setState({
      capabilities: { 'assistant.use': 'none', 'patients.view': 'all' },
    });
    const { unmount } = renderWithQuery(<SidebarNavigation />);
    expect(screen.queryByRole('link', { name: 'Assistant' })).toBeNull();
    unmount();

    renderWithQuery(<HomePage />);
    await waitFor(() => {
      expect(document.querySelector('[data-tool="assistant"]')).toBeNull();
    });
  });

  it('shows the no-access state on /assistant when assistant.use is explicitly none', () => {
    useAuthStore.setState({
      capabilities: { 'assistant.use': 'none' },
    });
    renderWithQuery(<AssistantPage />);
    expect(screen.getByText('Not part of your access')).toBeTruthy();
    expect(screen.getByText(ASSISTANT_MESSAGES.noAccess)).toBeTruthy();
    expect(screen.getByRole('link', { name: /Back to CRM/i }).getAttribute('href')).toBe('/dashboard');
  });

  it('blocks direct route access when the permitted user has no availability value', () => {
    useAuthStore.setState({
      capabilities: { 'assistant.use': 'all' },
    });
    renderWithQuery(<AssistantPage />);
    expect(screen.getByText('Assistant unavailable')).toBeTruthy();
    expect(screen.getByText(ASSISTANT_MESSAGES.disabled)).toBeTruthy();
    expect(screen.queryByText('Welcome to your clinic assistant')).toBeNull();
  });

  it('allows an authorized user to open the assistant when /aether/status reports available', async () => {
    useAuthStore.setState({
      capabilities: { 'assistant.use': 'all', 'patients.view': 'all', 'settings.view': 'all' },
    });
    renderWithQuery(<AssistantPage />);
    await waitFor(() => {
      expect(screen.getByText('Welcome to your clinic assistant')).toBeTruthy();
    });
    expect(screen.queryByText('Assistant unavailable')).toBeNull();
  });

  it('shows the home tile and sidebar link when /aether/status reports available', async () => {
    useAuthStore.setState({
      role: 'admin',
      capabilities: { 'assistant.use': 'all', 'patients.view': 'all', 'settings.view': 'all' },
    });
    renderWithQuery(<HomePage />);
    await waitFor(() => {
      expect(document.querySelector('[data-tool="assistant"]')).not.toBeNull();
    });
    renderWithQuery(<SidebarNavigation />);
    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'Assistant' })).not.toBeNull();
    });
  });

  it('hides the assistant while availability is still loading', async () => {
    mockGet.mockResolvedValueOnce(new Promise(() => {}));
    useAuthStore.setState({
      role: 'admin',
      capabilities: { 'assistant.use': 'all', 'patients.view': 'all', 'settings.view': 'all' },
    });
    renderWithQuery(<HomePage />);
    expect(document.querySelector('[data-tool="assistant"]')).toBeNull();
    renderWithQuery(<SidebarNavigation />);
    expect(screen.queryByRole('link', { name: 'Assistant' })).toBeNull();
  });
});

describe('AssistantChat experience', () => {
  it('shows empty state, disclaimer, and a Back to CRM link', () => {
    renderWithQuery(<AssistantChat />);

    expect(screen.getByTestId('assistant-empty-state')).toBeTruthy();
    expect(screen.getByText('Welcome to your clinic assistant')).toBeTruthy();
    expect(screen.getByTestId('assistant-disclaimer').textContent).toContain(ASSISTANT_DISCLAIMER);
    expect(screen.getByRole('link', { name: /Back to CRM/i }).getAttribute('href')).toBe('/dashboard');
  });

  it('prevents duplicate submissions, shows loading state, and carries history_token across turns', async () => {
    let resolveFirst!: (val: unknown) => void;
    mockPost.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveFirst = resolve;
        }),
    );

    renderWithQuery(<AssistantChat />);

    const input = screen.getByLabelText('Your question');
    fireEvent.change(input, { target: { value: 'How do I view scheduled appointments?' } });

    const form = input.closest('form')!;
    fireEvent.submit(form);
    fireEvent.submit(form);

    // Only one network request sent even with rapid duplicate submit
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('assistant-loading')).toBeTruthy();
    expect(screen.getByText('Preparing a reply...')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Sending/i }).hasAttribute('disabled')).toBe(true);
    expect(screen.getByText('How do I view scheduled appointments?')).toBeTruthy();

    resolveFirst({
      data: {
        answer: `Use Appointments to review scheduled visits.\n\n${ASSISTANT_DISCLAIMER}`,
        disclaimer: ASSISTANT_DISCLAIMER,
        history_token: 'signed-turn-1',
      },
    });

    await waitFor(() => {
      expect(screen.getByText('Use Appointments to review scheduled visits.')).toBeTruthy();
    });
    expect(screen.queryByTestId('assistant-loading')).toBeNull();

    const [url, firstPayload, firstConfig] = mockPost.mock.calls[0];
    expect(url).toBe('/aether/assistant');
    expect(firstConfig?.signal).toBeInstanceOf(AbortSignal);
    expect(firstPayload).toMatchObject({
      intent: 'help',
      section: 'appointments',
      topic: null,
      date_from: null,
      date_to: null,
      message: 'How do I view scheduled appointments?',
      history_token: null,
    });
    expect(firstPayload.conversation_id).toMatch(/^[0-9a-f-]{36}$/i);
    expect(firstPayload.idempotency_key).toMatch(/^[0-9a-f-]{36}$/i);

    mockPost.mockResolvedValueOnce({
      data: {
        answer: `Appointments follow your clinic permissions.\n\n${ASSISTANT_DISCLAIMER}`,
        disclaimer: ASSISTANT_DISCLAIMER,
        history_token: 'signed-turn-2',
      },
    });

    fireEvent.change(screen.getByLabelText('Your question'), {
      target: { value: 'Who can see them?' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => {
      expect(screen.getByText('Appointments follow your clinic permissions.')).toBeTruthy();
    });
    const [, secondPayload] = mockPost.mock.calls[1];
    expect(secondPayload.conversation_id).toBe(firstPayload.conversation_id);
    expect(secondPayload.idempotency_key).not.toBe(firstPayload.idempotency_key);
    expect(secondPayload.history_token).toBe('signed-turn-1');
  });

  it('ignores Enter while composing IME text', () => {
    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question');
    fireEvent.change(input, { target: { value: 'नमस्ते' } });
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true });
    expect(mockPost).not.toHaveBeenCalled();
  });

  it('validates multilingual input by code points and keeps an over-limit draft', () => {
    renderWithQuery(<AssistantChat />);
    const question = 'न'.repeat(1001);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: question } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(screen.getByRole('alert').textContent).toContain(ASSISTANT_MESSAGES.tooLong);
    expect(input.value).toBe(question);
    expect(mockPost).not.toHaveBeenCalled();
  });

  it('validates the schedule overview date range inclusively (31 calendar days max) before sending', () => {
    renderWithQuery(<AssistantChat />);
    fireEvent.click(screen.getByRole('button', { name: 'Schedule overview' }));
    fireEvent.change(screen.getByLabelText('From date'), { target: { value: '2026-12-01' } });
    fireEvent.change(screen.getByLabelText('To date'), { target: { value: '2027-01-01' } });
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Show schedule' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(screen.getByRole('alert').textContent).toBe('Please choose a date range of 31 days or fewer.');
    expect(mockPost).not.toHaveBeenCalled();

    // Changing to 31 inclusive calendar days clears the alert and is allowed
    fireEvent.change(screen.getByLabelText('To date'), { target: { value: '2026-12-31' } });
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(mockPost.mock.calls[0][1]).toMatchObject({
      intent: 'appointments',
      date_from: '2026-12-01',
      date_to: '2026-12-31',
    });
  });

  it('aborts and ignores an in-flight reply when starting a new conversation', async () => {
    let resolvePending!: (val: unknown) => void;
    let capturedSignal: AbortSignal | undefined;
    mockPost.mockImplementationOnce((_url: string, _body: unknown, config?: { signal?: AbortSignal }) => {
      capturedSignal = config?.signal;
      return new Promise((resolve) => {
        resolvePending = resolve;
      });
    });

    renderWithQuery(<AssistantChat />);
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Old question' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(screen.getByTestId('assistant-loading')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'New conversation' }));

    expect(capturedSignal?.aborted).toBe(true);
    expect(screen.queryByTestId('assistant-loading')).toBeNull();
    expect(screen.getByTestId('assistant-empty-state')).toBeTruthy();

    resolvePending({
      data: {
        answer: `Stale reply from previous conversation.\n\n${ASSISTANT_DISCLAIMER}`,
        disclaimer: ASSISTANT_DISCLAIMER,
        history_token: 'stale-token',
      },
    });

    await Promise.resolve();
    expect(screen.queryByText('Stale reply from previous conversation.')).toBeNull();
    expect((screen.getByLabelText('Your question') as HTMLTextAreaElement).disabled).toBe(false);
  });

  it('renders clickable PubMed source links safely for research responses', async () => {
    mockPost.mockResolvedValueOnce({
      data: {
        answer: [
          'Published studies suggest structured exercise supports recovery.',
          '',
          'PubMed research results:',
          '- Exercise for chronic low back pain (PMID: 34567890) — https://pubmed.ncbi.nlm.nih.gov/34567890/',
          '- Rehabilitation review (PMID unavailable; PubMed link omitted.)',
          '',
          ASSISTANT_DISCLAIMER,
        ].join('\n'),
        disclaimer: ASSISTANT_DISCLAIMER,
        history_token: 'tok-pubmed',
      },
    });

    renderWithQuery(<AssistantChat />);

    fireEvent.click(screen.getByRole('button', { name: 'Research summary' }));
    fireEvent.change(screen.getByLabelText('Your question'), {
      target: { value: 'Share research on low back pain.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const sourceLink = await screen.findByRole('link', { name: /Exercise for chronic low back pain/i });
    expect(sourceLink.getAttribute('href')).toBe('https://pubmed.ncbi.nlm.nih.gov/34567890/');
    expect(sourceLink.getAttribute('target')).toBe('_blank');
    expect(sourceLink.getAttribute('rel')).toContain('noopener');
    expect(screen.getByText(/Rehabilitation review/)).toBeTruthy();
    expect(screen.getByText(/PMID unavailable; PubMed link omitted\./)).toBeTruthy();
    expect(screen.getByTestId('assistant-disclaimer').textContent).toContain(ASSISTANT_DISCLAIMER);
  });

  it('shows the disabled message, marks the message not sent, restores draft, and lets the user dismiss', async () => {
    mockPost.mockRejectedValueOnce({
      response: { status: 503, data: { detail: 'Aether runtime switch disabled by operator' } },
      message: 'Aether runtime switch disabled by operator',
    });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: 'Hello clinic assistant' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('The assistant is currently unavailable. Please try again later.');
    expect(alert.textContent).not.toMatch(/aether|503|operator/i);
    expect(screen.getByText('Not sent')).toBeTruthy();
    expect(input.value).toBe('Hello clinic assistant');
    expect(input.disabled).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: 'Dismiss message' }));
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('shows the specific length message on HTTP 413 and preserves the unsent draft', async () => {
    mockPost.mockRejectedValueOnce({
      response: { status: 413, data: { detail: 'request too large' } },
    });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: 'A supported-length question' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect((await screen.findByRole('alert')).textContent).toContain(ASSISTANT_MESSAGES.tooLong);
    expect(input.value).toBe('A supported-length question');
    expect(screen.getByText('Not sent')).toBeTruthy();
  });

  it('shows a retry message for a busy assistant and preserves the draft', async () => {
    mockPost.mockRejectedValueOnce({
      response: { status: 503, data: { detail: 'Assistant is busy' } },
    });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: 'Please help' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(ASSISTANT_MESSAGES.busy);
    expect(alert.textContent).not.toContain('Assistant is busy');
    expect(input.value).toBe('Please help');
  });

  it('requires starting a new conversation after an expired history token instead of continuing silently', async () => {
    mockPost
      .mockResolvedValueOnce({
        data: {
          answer: `First reply.\n\n${ASSISTANT_DISCLAIMER}`,
          disclaimer: ASSISTANT_DISCLAIMER,
          history_token: 'expiring-token',
        },
      })
      .mockRejectedValueOnce({
        response: { status: 400, data: { detail: 'Conversation history token is invalid or expired.' } },
      })
      .mockResolvedValueOnce({
        data: {
          answer: `Fresh reply.\n\n${ASSISTANT_DISCLAIMER}`,
          disclaimer: ASSISTANT_DISCLAIMER,
          history_token: 'fresh-token',
        },
      });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;

    fireEvent.change(input, { target: { value: 'First' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('First reply.');
    const firstConversationId = mockPost.mock.calls[0][1].conversation_id;

    fireEvent.change(input, { target: { value: 'Second' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(ASSISTANT_MESSAGES.sessionExpired);
    expect(alert.textContent).not.toMatch(/token/i);
    expect(screen.queryByRole('button', { name: 'Dismiss message' })).toBeNull();
    expect(input.disabled).toBe(true);
    expect(screen.getByRole('button', { name: 'Send' }).hasAttribute('disabled')).toBe(true);

    // Submitting the form directly cannot bypass the expired-session block
    fireEvent.submit(input.closest('form')!);
    expect(mockPost).toHaveBeenCalledTimes(2);

    // Starting a new conversation clears old messages, rotates conversation_id, and preserves the draft
    fireEvent.click(screen.getByRole('button', { name: 'Start new conversation' }));
    expect(screen.queryByText('First reply.')).toBeNull();
    expect(input.disabled).toBe(false);
    expect(input.value).toBe('Second');

    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('Fresh reply.');
    expect(mockPost.mock.calls[2][1].conversation_id).not.toBe(firstConversationId);
    expect(mockPost.mock.calls[2][1].history_token).toBeNull();
    expect(mockPost.mock.calls[2][1].idempotency_key).not.toBe(mockPost.mock.calls[1][1].idempotency_key);
  });

  it('keeps the existing history token when a transient 503 failure occurs', async () => {
    mockPost
      .mockResolvedValueOnce({
        data: {
          answer: `First reply.\n\n${ASSISTANT_DISCLAIMER}`,
          disclaimer: ASSISTANT_DISCLAIMER,
          history_token: 'valid-token',
        },
      })
      .mockRejectedValueOnce({
        response: { status: 503, data: { detail: 'Assistant is temporarily unavailable.' } },
      })
      .mockResolvedValueOnce({
        data: {
          answer: `Second reply.\n\n${ASSISTANT_DISCLAIMER}`,
          disclaimer: ASSISTANT_DISCLAIMER,
          history_token: 'valid-token-2',
        },
      });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question');

    fireEvent.change(input, { target: { value: 'First' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('First reply.');

    fireEvent.change(input, { target: { value: 'Second' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByRole('alert');

    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('Second reply.');
    expect(mockPost.mock.calls[2][1].history_token).toBe('valid-token');
    expect(mockPost.mock.calls[2][1].idempotency_key).not.toBe(mockPost.mock.calls[1][1].idempotency_key);
  });

  it('shows the clinic usage limit message on 429 limit exhaustion', async () => {
    mockPost.mockRejectedValueOnce({
      response: {
        status: 429,
        data: { detail: 'The clinic assistant usage limit has been reached.' },
      },
    });

    renderWithQuery(<AssistantChat />);
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(
      'Your clinic has reached its assistant usage limit. Please contact your clinic administrator.',
    );
  });

  it('shows the no-access alert with Back to CRM link on a mid-session 403', async () => {
    mockPost.mockRejectedValueOnce({
      response: { status: 403, data: { detail: 'Missing capability: assistant.use' } },
    });

    renderWithQuery(<AssistantChat />);
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(ASSISTANT_MESSAGES.noAccess);
    expect(alert.textContent).not.toContain('assistant.use');
    expect(alert.querySelector('a')?.getAttribute('href')).toBe('/dashboard');
  });

  it('shows the generic failure message on network errors without leaking raw error text', async () => {
    mockPost.mockRejectedValueOnce(new Error('Network Error: ECONNREFUSED internal.service'));

    renderWithQuery(<AssistantChat />);
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain("We couldn't complete that request. Please try again.");
    expect(alert.textContent).not.toMatch(/ECONNREFUSED|internal\.service/i);
    expect((screen.getByLabelText('Your question') as HTMLTextAreaElement).value).toBe('Hello');
  });

  it('rejects input above the backend character limit and keeps the draft', () => {
    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    const overLimit = 'x'.repeat(1001);
    fireEvent.change(input, { target: { value: overLimit } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(screen.getByRole('alert').textContent).toContain(ASSISTANT_MESSAGES.tooLong);
    expect(input.value).toBe(overLimit);
    expect(mockPost).not.toHaveBeenCalled();
  });

  it('hides the character counter at 799 characters and shows it at 800', () => {
    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question');
    fireEvent.change(input, { target: { value: 'a'.repeat(799) } });
    expect(screen.queryByText(/799\s*\/\s*1,?000/)).toBeNull();
    fireEvent.change(input, { target: { value: 'a'.repeat(800) } });
    expect(screen.getByText(/800\s*\/\s*1,?000/)).toBeTruthy();
  });

  it('allows input at exactly the 1000-character boundary', async () => {
    mockPost.mockResolvedValueOnce({
      data: {
        answer: `Fine.\n\n${ASSISTANT_DISCLAIMER}`,
        disclaimer: ASSISTANT_DISCLAIMER,
        history_token: null,
      },
    });
    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: 'a'.repeat(1000) } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('Fine.');
    expect(mockPost).toHaveBeenCalledTimes(1);
  });

  it('treats a structured CONVERSATION_EXPIRED code as session expiry and clears the token', async () => {
    mockPost
      .mockResolvedValueOnce({
        data: {
          answer: `First reply.\n\n${ASSISTANT_DISCLAIMER}`,
          disclaimer: ASSISTANT_DISCLAIMER,
          history_token: 'turn-1',
        },
      })
      .mockRejectedValueOnce({
        response: { status: 400 },
        apiErrorCode: 'CONVERSATION_EXPIRED',
      });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;

    fireEvent.change(input, { target: { value: 'First' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await screen.findByText('First reply.');

    fireEvent.change(input, { target: { value: 'Second' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(ASSISTANT_MESSAGES.sessionExpired);
    expect(alert.textContent).not.toMatch(/token/i);
    expect(input.disabled).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Start new conversation' }));
    expect(input.disabled).toBe(false);
    expect(input.value).toBe('Second');
  });

  it('treats a structured ASSISTANT_DAILY_LIMIT code as the daily-limit message', async () => {
    mockPost.mockRejectedValueOnce({
      response: { status: 429 },
      apiErrorCode: 'ASSISTANT_DAILY_LIMIT',
    });

    renderWithQuery(<AssistantChat />);
    const input = screen.getByLabelText('Your question') as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(ASSISTANT_MESSAGES.dailyLimit);
    expect(alert.textContent).not.toMatch(/daily_limit|429/i);
  });

  it('maps structured 403 no_access without leaking the capability key', async () => {
    mockPost.mockRejectedValueOnce({
      response: { status: 403, data: { detail: 'Missing required capability: assistant.use' } },
      apiErrorCode: 'PERMISSION_DENIED',
    });

    renderWithQuery(<AssistantChat />);
    fireEvent.change(screen.getByLabelText('Your question'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain(ASSISTANT_MESSAGES.noAccess);
    expect(alert.textContent).not.toContain('assistant.use');
  });
});
