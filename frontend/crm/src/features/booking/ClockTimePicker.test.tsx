import React, { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { dictionary } from '../../lib/i18n';
import '../../lib/i18n/test-support';
import { ClockTimePicker, angleToHour, angleToMinute, formatTime12, to24h } from './ClockTimePicker';

const en = dictionary('en');
const hi = dictionary('hi');

function Harness({ initial = '', onValue, t = en, disabled = false }: { initial?: string; onValue?: (v: string) => void; t?: typeof en; disabled?: boolean }) {
  const [value, setValue] = useState(initial);
  return (
    <ClockTimePicker
      id="visit-time"
      value={value}
      disabled={disabled}
      copy={t.clock}
      emptyLabel={t.anyTime}
      onChange={(v) => {
        setValue(v);
        onValue?.(v);
      }}
    />
  );
}

const trigger = () => screen.getByRole('button', { name: /Any time|AM|PM/ });
const dialog = () => screen.getByRole('dialog');

afterEach(cleanup);

describe('clock maths', () => {
  it('turns a place on the dial into an hour', () => {
    expect(angleToHour(0)).toBe(12);
    expect(angleToHour(90)).toBe(3);
    expect(angleToHour(180)).toBe(6);
    expect(angleToHour(270)).toBe(9);
    expect(angleToHour(29)).toBe(1);
    expect(angleToHour(359)).toBe(12);
  });
  it('turns a place on the dial into a minute in steps of 5', () => {
    expect(angleToMinute(0)).toBe(0);
    expect(angleToMinute(6)).toBe(0);
    expect(angleToMinute(90)).toBe(15);
    expect(angleToMinute(180)).toBe(30);
    expect(angleToMinute(33)).toBe(5);
    expect(angleToMinute(359)).toBe(0);
  });
  it('reads 12 hour time on a 24 hour clock', () => {
    expect(to24h(10, 'pm')).toBe(22);
    expect(to24h(12, 'am')).toBe(0);
    expect(to24h(12, 'pm')).toBe(12);
    expect(to24h(1, 'am')).toBe(1);
    expect(formatTime12('22:35')).toBe('10:35 PM');
    expect(formatTime12('00:05')).toBe('12:05 AM');
    expect(formatTime12('')).toBe('');
  });
});

describe('the clock picker', () => {
  it('shows no preset times: the dial is closed until it is clicked', () => {
    render(<Harness />);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('option')).toBeNull();
    expect(trigger().textContent).toContain('Any time');
  });

  it('hour first, then minute, then AM or PM, and saves the time picked', () => {
    const seen = vi.fn();
    render(<Harness onValue={seen} />);
    fireEvent.click(trigger());
    expect(within(dialog()).getAllByRole('button', { name: /o'clock/ })).toHaveLength(12);
    expect(within(dialog()).queryAllByRole('button', { name: /minutes/ })).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: "10 o'clock" }));
    // now the minutes: twelve places, five minutes apart
    const minutes = within(dialog()).getAllByRole('button', { name: /minutes/ });
    expect(minutes.map((b) => b.textContent)).toEqual(['00', '05', '10', '15', '20', '25', '30', '35', '40', '45', '50', '55']);
    fireEvent.click(screen.getByRole('button', { name: '35 minutes' }));
    fireEvent.click(screen.getByRole('button', { name: 'PM' }));
    fireEvent.click(screen.getByRole('button', { name: en.clock.set }));

    expect(seen).toHaveBeenLastCalledWith('22:35');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(trigger().textContent).toContain('10:35 PM');
  });

  it('can be typed with the keyboard: hour, minute and AM or PM', () => {
    const seen = vi.fn();
    render(<Harness onValue={seen} />);
    fireEvent.click(trigger());
    fireEvent.change(screen.getByRole('textbox', { name: en.clock.hour }), { target: { value: '7' } });
    fireEvent.change(screen.getByRole('combobox', { name: en.clock.minute }), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: 'PM' }));
    fireEvent.click(screen.getByRole('button', { name: en.clock.set }));
    expect(seen).toHaveBeenLastCalledWith('19:05');
  });

  it('moves round the dial with the arrow keys and picks with Enter', () => {
    const seen = vi.fn();
    render(<Harness initial="09:00" onValue={seen} />);
    fireEvent.click(trigger());
    const nine = screen.getByRole('button', { name: "9 o'clock" });
    expect(nine.getAttribute('tabindex')).toBe('0');
    fireEvent.keyDown(nine, { key: 'ArrowRight' });
    const ten = screen.getByRole('button', { name: "10 o'clock" });
    expect(ten.getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(ten); // Enter on a button is a click with no pointer
    expect(within(dialog()).getAllByRole('button', { name: /minutes/ })).toHaveLength(12);
    fireEvent.click(screen.getByRole('button', { name: en.clock.set }));
    expect(seen).toHaveBeenLastCalledWith('10:00');
  });

  it('keeps the time that was there if the person cancels, and clears it on Any time', () => {
    const seen = vi.fn();
    render(<Harness initial="14:30" onValue={seen} />);
    fireEvent.click(trigger());
    fireEvent.click(screen.getByRole('button', { name: "5 o'clock" }));
    fireEvent.click(screen.getByRole('button', { name: en.clock.cancel }));
    expect(seen).not.toHaveBeenCalled();
    expect(trigger().textContent).toContain('2:30 PM');

    fireEvent.click(trigger());
    fireEvent.click(within(dialog()).getByRole('button', { name: en.anyTime }));
    expect(seen).toHaveBeenLastCalledWith('');
    expect(trigger().textContent).toContain('Any time');
  });

  it('closes on Escape and cannot be opened while disabled', () => {
    render(<Harness disabled />);
    expect((trigger() as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    render(<Harness />);
    fireEvent.click(trigger());
    fireEvent.keyDown(dialog(), { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('has the same controls in Hindi', () => {
    render(<Harness t={hi} />);
    fireEvent.click(screen.getByRole('button', { name: hi.anyTime }));
    expect(screen.getByRole('button', { name: hi.clock.hourOption(10) })).toBeTruthy();
    expect(screen.getByRole('button', { name: hi.clock.set })).toBeTruthy();
  });
});
