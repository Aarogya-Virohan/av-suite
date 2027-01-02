import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { ToolCheckboxes } from './components/ToolCheckboxes';
import { defaultToolsForNewRole } from './tools';

const box = (key: string) => document.getElementById(`tool-${key}`) as HTMLInputElement;

describe('ToolCheckboxes (CRM-6)', () => {
  afterEach(cleanup);
  it('shows the 4 tools in contract order and toggles one', () => {
    const onChange = vi.fn();
    render(<ToolCheckboxes value={['posture-tool']} onChange={onChange} role="therapist" />);
    const boxes = screen.getAllByRole('checkbox');
    expect(boxes).toHaveLength(4);
    expect(boxes.map((b) => b.id)).toEqual(['tool-psycho-social-screening', 'tool-exercise-library', 'tool-posture-tool', 'tool-ai-assistant']);
    expect(box('psycho-social-screening').checked).toBe(false);
    expect(box('posture-tool').checked).toBe(true);
    expect(box('ai-assistant').checked).toBe(false);
    fireEvent.click(box('exercise-library'));
    expect(onChange).toHaveBeenCalledWith(['posture-tool', 'exercise-library']);
  });
  it('hides a tool that is not in the plan, nothing about plans is shown (D5/D6)', () => {
    render(<ToolCheckboxes value={[]} onChange={() => {}} role="therapist" available={{ 'posture-tool': false }} />);
    expect(box('posture-tool')).toBeNull();
    expect(screen.getAllByRole('checkbox')).toHaveLength(3);
    expect(screen.queryByText(/plan/i)).toBeNull();
  });
  it('hides Assistant while the platform assistant switch is off', () => {
    render(<ToolCheckboxes value={[]} onChange={() => {}} role="admin" available={{ 'ai-assistant': false }} />);
    expect(box('ai-assistant')).toBeNull();
    expect(screen.queryByText('Assistant')).toBeNull();
  });
  it('leaves Assistant unchecked for a new admin and allows an explicit opt-in', () => {
    const defaults = defaultToolsForNewRole('admin', {
      'psycho-social-screening': true,
      'exercise-library': true,
      'posture-tool': true,
      'ai-assistant': true,
    });
    expect(defaults).toEqual(['psycho-social-screening', 'exercise-library', 'posture-tool']);
    const onChange = vi.fn();
    render(<ToolCheckboxes value={defaults} onChange={onChange} role="admin" available={{ 'ai-assistant': true }} />);
    expect(box('ai-assistant').checked).toBe(false);
    fireEvent.click(box('ai-assistant'));
    expect(onChange).toHaveBeenCalledWith([...defaults, 'ai-assistant']);
  });
  it('uses the one set of tool names (D1)', () => {
    render(<ToolCheckboxes value={[]} onChange={() => {}} role="therapist" />);
    expect(screen.getByText('Psychosocial Screening')).toBeTruthy();
    expect(screen.getByText('Exercise Library')).toBeTruthy();
    expect(screen.getByText('Posture Analysis')).toBeTruthy();
    expect(screen.getByRole('checkbox', { name: /Assistant/ })).toBeTruthy();
    expect(screen.getByText('Assistant')).toBeTruthy();
    expect(screen.queryByText(/Aether/i)).toBeNull();
  });
  it('marks Psychosocial as assign only for front desk', () => {
    render(<ToolCheckboxes value={[]} onChange={() => {}} role="front_desk" />);
    expect(screen.getByText('(assign only)')).toBeTruthy();
    expect(screen.getByText(/Cannot see the answers/)).toBeTruthy();
  });
});
