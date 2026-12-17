// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { useState } from 'react';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RepeatPicker } from './RepeatPicker';

const TODAY = '2026-12-15';

afterEach(cleanup);

function Harness({
  initial = '',
  hint = null,
  onValue,
  onDate,
}: {
  initial?: string;
  hint?: string | null;
  onValue?: (v: string) => void;
  onDate?: (d: string) => void;
}) {
  const [value, setValue] = useState(initial);
  const [date, setDate] = useState('');
  return (
    <>
      <RepeatPicker
        value={value}
        onChange={(v) => {
          setValue(v);
          onValue?.(v);
        }}
        date={date}
        onDateChange={(d) => {
          setDate(d);
          onDate?.(d);
        }}
        today={TODAY}
        defaultHint={hint}
      />
      <button type="button" onClick={() => setValue('')}>
        outside reset
      </button>
    </>
  );
}

const group = () => screen.getByRole('group', { name: 'Repeat' });
const checked = () => within(group()).getAllByRole('radio', { checked: true });
const repeatBtn = () => screen.getByRole('button', { name: 'Repeat' });
const live = () => document.getElementById('repeat-note')!;
const radio = (name: string) => screen.getByRole('radio', { name });
const dateRow = () => screen.getByText('Choose a date', { exact: true });
const months = () => screen.queryByRole('group', { name: 'Month' });
const pickMonth = (i: number) => userEvent.click(within(months()!).getAllByRole('button')[i]);
const sub = () => document.getElementById('repeat-date-sub')!.textContent;
/** Classes that are not colours: selecting must leave all of these alone. */
const layout = (el: Element) =>
  el.className
    .split(/\s+/)
    .filter((c) => c && !/^(hover:)?(border|bg|text)-(grove|grove-wash|line|card|ink|ink-2|white|slate-300)$/.test(c))
    .sort();

describe('RepeatPicker', () => {
  it('starts at Just once: one checked radio, Repeat collapsed, no gaps shown', () => {
    render(<Harness />);
    expect(checked()).toHaveLength(1);
    expect(checked()[0]).toHaveAccessibleName('Just once');
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('radio', { name: 'Every 4 weeks' })).toBeNull();
    expect(screen.queryByText('Choose a date')).toBeNull();
    // Repeat is a button, never a radio
    expect(screen.queryByRole('radio', { name: 'Repeat' })).toBeNull();
  });

  it('Repeat selects every 4 weeks first and opens the gaps, the divider and Choose a date', async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);
    await userEvent.click(repeatBtn());
    expect(onValue).toHaveBeenLastCalledWith('4');
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('After a fixed gap')).toBeInTheDocument();
    for (const name of ['Every 2 weeks', 'Every 4 weeks', 'Every 6 months']) {
      expect(screen.getByRole('radio', { name })).toBeInTheDocument();
    }
    expect(screen.getByText('or')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Choose a date' })).toBeInTheDocument();
    expect(screen.getByText('Pick the next date from the calendar')).toBeInTheDocument();
    expect(checked()).toHaveLength(1);
    expect(checked()[0]).toHaveAccessibleName('Every 4 weeks');
  });

  it.each([
    ['Every 2 weeks', '2'],
    ['Every 4 weeks', '4'],
    ['Every 6 months', '26'],
  ])('%s sends %s', async (name, sent) => {
    const onValue = vi.fn();
    // start on a different gap so the click is a real change
    render(<Harness initial={sent === '4' ? '2' : '4'} onValue={onValue} />);
    await userEvent.click(radio(name));
    expect(onValue).toHaveBeenLastCalledWith(sent);
    expect(checked()).toHaveLength(1);
    expect(checked()[0]).toHaveAccessibleName(name);
  });

  it('Choose a date sends "date" and opens 12 months and the date field below the row', async () => {
    const onValue = vi.fn();
    render(<Harness initial="4" onValue={onValue} />);
    await userEvent.click(screen.getByText('Choose a date'));
    expect(onValue).toHaveBeenLastCalledWith('date');
    expect(within(screen.getByRole('group', { name: 'Month' })).getAllByRole('button')).toHaveLength(12);
    expect(screen.getByLabelText('Date')).toBeInTheDocument();
    expect(checked()).toHaveLength(1);
    expect(checked()[0]).toHaveAccessibleName('Choose a date');
  });

  it('Just once sends an empty value and closes Repeat', async () => {
    const onValue = vi.fn();
    render(<Harness initial="26" onValue={onValue} />);
    await userEvent.click(screen.getByText('Just once'));
    expect(onValue).toHaveBeenLastCalledWith('');
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('radio', { name: 'Every 6 months' })).toBeNull();
    expect(checked()[0]).toHaveAccessibleName('Just once');
  });

  it('a value that arrives already set opens Repeat by itself', () => {
    render(<Harness initial="26" hint="Clinic default for PHQ-9: every 6 months." />);
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'true');
    expect(checked()[0]).toHaveAccessibleName('Every 6 months');
    expect(screen.getByText('Clinic default for PHQ-9: every 6 months.')).toBeInTheDocument();
  });

  it('a value returning to empty from outside closes Repeat', async () => {
    render(<Harness initial="4" />);
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'true');
    await userEvent.click(screen.getByRole('button', { name: 'outside reset' }));
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'false');
    expect(checked()[0]).toHaveAccessibleName('Just once');
  });

  it('Repeat selects the last gap used in this form', async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);
    await userEvent.click(repeatBtn());
    await userEvent.click(radio('Every 2 weeks'));
    await userEvent.click(screen.getByText('Just once'));
    await userEvent.click(repeatBtn());
    expect(onValue).toHaveBeenLastCalledWith('2');
    expect(checked()[0]).toHaveAccessibleName('Every 2 weeks');
  });

  it('a clinic default outside the gaps gets its own chip (2 x 2) and keeps it', async () => {
    render(<Harness initial="3" />);
    const three = screen.getByRole('radio', { name: 'Every 3 weeks' });
    expect(three).toBeChecked();
    expect(three.closest('.grid')).toHaveClass('grid-cols-2');
    await userEvent.click(radio('Every 2 weeks'));
    expect(screen.getByRole('radio', { name: 'Every 3 weeks' })).not.toBeChecked();
    expect(checked()).toHaveLength(1);
  });

  it('result line: a gap, a date, and no date yet', async () => {
    const onDate = vi.fn();
    render(<Harness initial="4" onDate={onDate} />);
    expect(live()).toHaveTextContent('Repeats every 4 weeks after the patient answers, until you stop it.');

    await userEvent.click(screen.getByText('Choose a date'));
    expect(live()).toHaveTextContent('Choose a date to see when it is due again.');
    expect(live()).not.toHaveTextContent('Repeats every');

    await userEvent.click(within(screen.getByRole('group', { name: 'Month' })).getAllByRole('button')[6]);
    expect(onDate).toHaveBeenLastCalledWith('2027-07-15');
    expect(live()).toHaveTextContent(/Due again on .*2027.*, then every 7 months until you stop it\./);
    expect(live()).not.toHaveTextContent('Choose a date to see');
    // the row now shows the chosen date as its second line
    expect(screen.queryByText('Pick the next date from the calendar')).toBeNull();
    // the note stays
    expect(live()).toHaveTextContent('A repeat never sends anything by itself.');
    expect(live()).toHaveAttribute('aria-live', 'polite');
  });

  it('keeps the clinic default hint', () => {
    render(<Harness initial="4" hint="Clinic default for PHQ-9: every 4 weeks." />);
    expect(live()).toHaveTextContent('Clinic default for PHQ-9: every 4 weeks.');
  });

  it('works from the keyboard: Tab to Repeat, Enter opens, arrows move between choices, Space picks the date row', async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);
    await userEvent.tab(); // Just once (the checked radio)
    expect(checked()[0]).toHaveFocus();
    await userEvent.tab(); // Repeat
    expect(repeatBtn()).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    expect(onValue).toHaveBeenLastCalledWith('4');
    expect(repeatBtn()).toHaveAttribute('aria-expanded', 'true');

    // Focus the checked gap and move with the arrow keys
    screen.getByRole('radio', { name: 'Every 4 weeks' }).focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(onValue).toHaveBeenLastCalledWith('26');
    await userEvent.keyboard('{ArrowRight}');
    expect(onValue).toHaveBeenLastCalledWith('date');
    expect(screen.getByRole('radio', { name: 'Choose a date' })).toHaveFocus();
    expect(screen.getByRole('group', { name: 'Month' })).toBeInTheDocument();
  });

  describe('calendar open and close', () => {
    it('a picked date stays chosen when the row is tapped again to close, and shows on the row and in the result line', async () => {
      const onValue = vi.fn();
      render(<Harness initial="4" onValue={onValue} />);
      await userEvent.click(dateRow());
      expect(months()).not.toBeNull();
      await pickMonth(6);
      expect(months()).not.toBeNull(); // picking a month does not close it
      await userEvent.click(dateRow());
      expect(months()).toBeNull();
      expect(onValue).toHaveBeenLastCalledWith('date');
      expect(radio('Choose a date')).toBeChecked();
      expect(sub()).toMatch(/2027/);
      expect(live()).toHaveTextContent(/Due again on .*2027.*, then every 7 months until you stop it\./);
      // tap again: opens, the earlier month is still pressed
      await userEvent.click(dateRow());
      expect(within(months()!).getAllByRole('button')[6]).toHaveAttribute('aria-pressed', 'true');
    });

    it('closed without a valid date it goes back to the last gap, never stuck on an empty date', async () => {
      const onValue = vi.fn();
      render(<Harness onValue={onValue} />);
      await userEvent.click(repeatBtn());
      await userEvent.click(radio('Every 6 months'));
      await userEvent.click(dateRow());
      expect(live()).toHaveTextContent('Choose a date to see when it is due again.');
      await userEvent.click(dateRow());
      expect(months()).toBeNull();
      expect(onValue).toHaveBeenLastCalledWith('26');
      expect(radio('Every 6 months')).toBeChecked();
      expect(live()).toHaveTextContent('Repeats every 6 months after the patient answers, until you stop it.');
      expect(live()).not.toHaveTextContent('Choose a date to see');
    });

    it('with no gap used yet, closing without a date goes to every 4 weeks', async () => {
      const onValue = vi.fn();
      render(<Harness initial="date" onValue={onValue} />);
      await userEvent.click(screen.getByRole('button', { name: 'Show calendar' }));
      await userEvent.click(screen.getByRole('button', { name: 'Hide calendar' }));
      expect(onValue).toHaveBeenLastCalledWith('4');
    });

    it('the chevron is its own button with aria-expanded, and one tap toggles once', async () => {
      const onValue = vi.fn();
      render(<Harness initial="4" onValue={onValue} />);
      const show = screen.getByRole('button', { name: 'Show calendar' });
      expect(show).toHaveAttribute('aria-expanded', 'false');
      expect(show.closest('label')).toBeNull();
      await userEvent.click(show);
      expect(onValue).toHaveBeenLastCalledWith('date');
      expect(months()).not.toBeNull();
      const hide = screen.getByRole('button', { name: 'Hide calendar' });
      expect(hide).toHaveAttribute('aria-expanded', 'true');
      await pickMonth(2);
      await userEvent.click(hide);
      expect(months()).toBeNull();
      expect(screen.getByRole('button', { name: 'Show calendar' })).toHaveAttribute('aria-expanded', 'false');
      expect(radio('Choose a date')).toBeChecked();
    });

    it('a gap after a date closes the calendar; coming back shows the earlier date', async () => {
      const onValue = vi.fn();
      render(<Harness initial="4" onValue={onValue} />);
      await userEvent.click(dateRow());
      await pickMonth(3);
      const picked = sub();
      await userEvent.click(radio('Every 2 weeks'));
      expect(onValue).toHaveBeenLastCalledWith('2');
      expect(months()).toBeNull();
      expect(live()).toHaveTextContent('Repeats every 2 weeks');
      expect(live()).not.toHaveTextContent('Due again');
      await userEvent.click(dateRow());
      expect(onValue).toHaveBeenLastCalledWith('date');
      expect(sub()).toBe(picked);
      expect(within(months()!).getAllByRole('button')[3]).toHaveAttribute('aria-pressed', 'true');
      expect(live()).toHaveTextContent('Due again on');
    });

    it('a date after a gap opens the calendar on the row tap', async () => {
      const onValue = vi.fn();
      render(<Harness initial="26" onValue={onValue} />);
      expect(months()).toBeNull();
      await userEvent.click(dateRow());
      expect(onValue).toHaveBeenLastCalledWith('date');
      expect(months()).not.toBeNull();
    });

    it('Just once after a date hides everything below and sends no repeat', async () => {
      const onValue = vi.fn();
      render(<Harness initial="4" onValue={onValue} />);
      await userEvent.click(dateRow());
      await pickMonth(1);
      await userEvent.click(radio('Just once'));
      expect(onValue).toHaveBeenLastCalledWith('');
      expect(months()).toBeNull();
      expect(screen.queryByText('Choose a date', { exact: true })).toBeNull();
      expect(screen.queryByRole('radio', { name: 'Every 4 weeks' })).toBeNull();
      expect(live()).not.toHaveTextContent('Due again');
      expect(live()).not.toHaveTextContent('Repeats every');
    });
  });

  describe('chips', () => {
    it('gap chips: "Every" on line 1, the gap on line 2, accessible name with a real space', async () => {
      render(<Harness initial="4" />);
      for (const [name, second] of [['Every 2 weeks', '2 weeks'], ['Every 4 weeks', '4 weeks'], ['Every 6 months', '6 months']]) {
        const label = radio(name).closest('label')!;
        const lines = [...label.querySelectorAll('span.whitespace-nowrap')].map((l) => l.textContent);
        expect(lines).toEqual(['Every', second]);
        expect(label.textContent).toBe(name);
      }
    });

    it('selecting changes colours only, never size, weight, padding or border width', async () => {
      render(<Harness />);
      const once = radio('Just once').closest('label')!;
      const onceOn = layout(once);
      const repeatOff = layout(repeatBtn());
      await userEvent.click(repeatBtn());
      expect(layout(once)).toEqual(onceOn);
      expect(layout(repeatBtn())).toEqual(repeatOff);

      const chip = (n: string) => radio(n).closest('label')!;
      const before = ['Every 2 weeks', 'Every 4 weeks', 'Every 6 months'].map((n) => layout(chip(n)));
      await userEvent.click(radio('Every 2 weeks'));
      const after = ['Every 2 weeks', 'Every 4 weeks', 'Every 6 months'].map((n) => layout(chip(n)));
      expect(after).toEqual(before);
      expect(after[0]).toEqual(after[1]);

      await userEvent.click(dateRow());
      const month = () => within(months()!).getAllByRole('button')[0];
      const monthOff = layout(month());
      await userEvent.click(month());
      expect(month()).toHaveAttribute('aria-pressed', 'true');
      expect(layout(month())).toEqual(monthOff);
    });
  });
});
