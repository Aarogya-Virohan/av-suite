import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { ListToolbar } from './ListControls';

afterEach(() => cleanup());

describe('ListToolbar Filters button (phone)', () => {
  it('starts closed, opens and closes, and points at the controls', () => {
    render(
      <ListToolbar active={0} onClear={() => {}}>
        <span>the controls</span>
      </ListToolbar>,
    );
    const button = screen.getByRole('button', { name: 'Filters' });
    expect(button.getAttribute('aria-expanded')).toBe('false');
    const panel = document.getElementById(button.getAttribute('aria-controls') as string) as HTMLElement;
    expect(panel).toBeTruthy();
    expect(panel.className).toContain('max-sm:hidden');
    fireEvent.click(button);
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(panel.className).not.toContain('max-sm:hidden');
    fireEvent.click(button);
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(panel.className).toContain('max-sm:hidden');
  });

  it('the controls exist once in the page, open or closed', () => {
    render(
      <ListToolbar active={1} onClear={() => {}}>
        <span>the controls</span>
      </ListToolbar>,
    );
    expect(screen.getAllByText('the controls')).toHaveLength(1);
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }));
    expect(screen.getAllByText('the controls')).toHaveLength(1);
  });

  it('shows the active count on the button, and Clear works while it is closed', () => {
    const onClear = vi.fn();
    render(
      <ListToolbar active={2} onClear={onClear}>
        <span>the controls</span>
      </ListToolbar>,
    );
    const button = screen.getByRole('button', { name: 'Filters (2)' });
    expect(button.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(screen.getByText('Clear (2)'));
    expect(onClear).toHaveBeenCalledTimes(1);
    expect(button.getAttribute('aria-expanded')).toBe('false');
  });

  it('with nothing active there is no count and no Clear', () => {
    render(
      <ListToolbar active={0} onClear={() => {}}>
        <span>the controls</span>
      </ListToolbar>,
    );
    expect(screen.getByRole('button', { name: 'Filters' })).toBeTruthy();
    expect(screen.queryByText(/Clear/)).toBeNull();
  });
});
