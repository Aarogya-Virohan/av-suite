// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { LanguageMenu } from './LanguageMenu';
import { testing, type LanguageInfo } from './runtime';

const info = (code: string, name: string, direction: 'ltr' | 'rtl' = 'ltr'): LanguageInfo => ({
  code,
  name,
  english_name: name,
  direction,
  date_locale: code,
  live: false,
});

beforeEach(() => testing.reset());
afterEach(cleanup);

describe('LanguageMenu', () => {
  it('is hidden when only English is offered', () => {
    const { container } = render(<LanguageMenu lang="en" onChange={() => {}} label="Language" />);
    expect(container.innerHTML).toBe('');
  });

  it('lists every offered language by its own name, with its own lang and dir, and picks one', () => {
    testing.setRegistry([info('en', 'English'), info('hi', 'हिन्दी'), info('ur', 'اردو', 'rtl')]);
    const onChange = vi.fn();
    render(<LanguageMenu lang="en" onChange={onChange} label="Language" />);
    fireEvent.click(screen.getByRole('button', { name: 'Language' }));
    const options = screen.getAllByRole('option');
    expect(options.map((o) => o.textContent)).toEqual(['English', 'हिन्दी', 'اردو']);
    expect(options[2].getAttribute('dir')).toBe('rtl');
    expect(options[2].getAttribute('lang')).toBe('ur');
    expect(options[0].getAttribute('aria-selected')).toBe('true');
    fireEvent.click(options[2]);
    expect(onChange).toHaveBeenCalledWith('ur');
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('closes with Escape and shows a language that was added to the registry later', async () => {
    testing.setRegistry([info('en', 'English'), info('hi', 'हिन्दी')]);
    render(<LanguageMenu lang="en" onChange={() => {}} label="Language" />);
    fireEvent.click(screen.getByRole('button', { name: 'Language' }));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('listbox')).toBeNull();
    testing.setRegistry([info('en', 'English'), info('hi', 'हिन्दी'), info('ta', 'தமிழ்')]);
    fireEvent.click(screen.getByRole('button', { name: 'Language' }));
    expect(await screen.findByRole('option', { name: 'தமிழ்' })).toBeTruthy();
  });
});
