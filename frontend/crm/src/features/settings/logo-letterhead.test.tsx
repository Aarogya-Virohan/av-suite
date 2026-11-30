import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { LogoLetterheadField } from './components/LogoLetterheadField';
import * as api from './api';

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
vi.mock('../../lib/hub', () => ({ asset: (p: string) => p }));

const PNG = 'data:image/png;base64,iVBORw0KGgo=';

function setup(mode: 'as_is' | 'white' | 'transparent' = 'as_is') {
  return render(
    <LogoLetterheadField
      logo={PNG}
      mode={mode}
      canEdit
      savedLowContrast={false}
      isSaved
      doctorName="Dr Asha"
      phone="9811"
      email="a@b.in"
      onLogoChange={vi.fn()}
      onModeChange={vi.fn()}
    />,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('LogoLetterheadField (N3)', () => {
  it('shows "Processing..." next to the preview while the logo is processed, then hides it', async () => {
    let finish: (v: api.LogoPreview) => void = () => {};
    vi.spyOn(api, 'previewLogo').mockImplementation(
      () => new Promise<api.LogoPreview>((resolve) => (finish = resolve)),
    );
    setup();
    const loader = await screen.findByTestId('logo-processing');
    expect(loader.textContent).toContain('Processing...');
    // It sits in the same block as the preview heading.
    expect(loader.parentElement?.textContent).toContain('Report letterhead preview');
    finish({ logo: PNG, letterhead_logo: PNG, width: 10, height: 10, low_contrast: false });
    await waitFor(() => expect(screen.queryByTestId('logo-processing')).toBeNull());
  });

  it('shows the loader again when the background option changes', async () => {
    const spy = vi.spyOn(api, 'previewLogo').mockResolvedValue({
      logo: PNG,
      letterhead_logo: PNG,
      width: 10,
      height: 10,
      low_contrast: false,
    });
    setup();
    await waitFor(() => expect(screen.queryByTestId('logo-processing')).toBeNull());
    let finish: (v: api.LogoPreview) => void = () => {};
    spy.mockImplementation(() => new Promise<api.LogoPreview>((resolve) => (finish = resolve)));
    fireEvent.click(screen.getByLabelText(/white background/i));
    expect(await screen.findByTestId('logo-processing')).toBeTruthy();
    finish({ logo: PNG, letterhead_logo: PNG, width: 10, height: 10, low_contrast: false });
    await waitFor(() => expect(screen.queryByTestId('logo-processing')).toBeNull());
  });

  it('draws no white tile behind the logo in White background mode', async () => {
    vi.spyOn(api, 'previewLogo').mockResolvedValue({
      logo: PNG,
      letterhead_logo: PNG,
      width: 10,
      height: 10,
      low_contrast: false,
    });
    setup('white');
    const img = await screen.findByAltText('Clinic logo on the report band');
    expect(img.parentElement?.className ?? '').not.toContain('bg-white');
    expect(img.className).toContain('object-contain');
  });
});
