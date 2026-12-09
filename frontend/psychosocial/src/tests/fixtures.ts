import type {
  Assignment, LinkRequest, Patient, PatientConsent, PatientSummary, PatientTrend, PriorityItem, ReferralAction,
  Scale, SentLink, SessionDetail, SessionSummary, WorklistRow,
} from '@/lib/types';

export const PATIENT_ID = 'p1';

export const patient: Patient = {
  id: PATIENT_ID, first_name: 'Ritu', last_name: 'Sharma', phone: '9876543210', age: 40, date_of_birth: null, gender: null, status: 'active',
};

export const scale = (over: Partial<Scale> = {}): Scale => ({
  scale_id: 'phq9', label: 'PHQ-9', score: 7, max_score: 27, band_label: 'Mild', band_level: 1, referral: false, ...over,
});

export const session = (over: Partial<SessionSummary> = {}): SessionSummary => ({
  id: 's1', assignment_id: 'a1', patient_id: PATIENT_ID, instrument_id: 'phq9', instrument_version: '1', short_name: 'PHQ-9',
  position: 0, status: 'completed', answered_count: 9, total_items: 9, started_at: '2026-12-01T10:00:00Z',
  completed_at: '2026-12-01T10:05:00Z', created_at: '2026-12-01T09:00:00Z', referral_flag: false, risk_item_flag: false,
  partial_risk: false, scales: [scale()], ...over,
});

export const assignment = (over: Partial<Assignment> = {}): Assignment => ({
  id: 'a1', patient_id: PATIENT_ID, status: 'active', effective_status: 'active', expires_at: '2026-12-12T10:00:00Z',
  created_at: '2026-12-01T09:00:00Z', assigned_by_name: 'Arjun Mehta',
  sessions: [session({ status: 'pending', answered_count: 0, completed_at: null, started_at: null, scales: [] })], ...over,
});

export const summary = (latest: SessionSummary[] = [session()]): PatientSummary => ({
  patient_id: PATIENT_ID, referral_flag: false, risk_item_flag: false, latest,
});

export const trend = (): PatientTrend => ({
  patient_id: PATIENT_ID,
  series: [{
    instrument_id: 'phq9', short_name: 'PHQ-9', scale_id: 'phq9', label: 'PHQ-9', max_score: 27, referral_from: 10,
    bands: [{ min_score: 0, max_score: 4, label: 'None-minimal', level: 0 }, { min_score: 5, max_score: 9, label: 'Mild', level: 1 }],
    points: [
      { session_id: 's1', completed_at: '2026-11-01T10:00:00Z', score: 12, band_label: 'Moderate', band_level: 2, referral: true },
      { session_id: 's2', completed_at: '2026-12-01T10:00:00Z', score: 7, band_label: 'Mild', band_level: 1, referral: false },
    ],
  }],
});

export const consent = (status: PatientConsent['status']): PatientConsent => ({
  status, recorded_at: status === 'none' ? null : '2026-11-20T10:00:00Z', outdated: false, request: null,
});

export const linkRequest = (over: Partial<LinkRequest> = {}): LinkRequest => ({
  id: 'r1', assignment_id: 'a1', patient_id: PATIENT_ID, patient_name: 'Ritu Sharma', screeners: ['PHQ-9'],
  sent_at: '2026-12-01T09:00:00Z', requested_at: '2026-12-02T09:00:00Z', ...over,
});

export const sentLink = (over: Partial<SentLink> = {}): SentLink => ({
  id: 'a1', patient_id: PATIENT_ID, patient_name: 'Ritu Sharma', screeners: ['PHQ-9'], status: 'pending',
  sent_at: '2026-12-01T09:00:00Z', expires_at: '2026-12-12T09:00:00Z', sent_by_name: 'Arjun Mehta', can_cancel: true, ...over,
});

export const row = (over: Partial<SessionSummary> = {}, patient_name = 'Ritu Sharma'): WorklistRow => ({
  session: session(over), patient_name, assignment_effective_status: 'active',
});

export const priority = (over: Partial<PriorityItem> = {}): PriorityItem => ({
  session_id: 's9', patient_id: PATIENT_ID, patient_name: 'Ritu Sharma', short_name: 'PHQ-9', status: 'completed',
  activity_at: '2026-12-03T09:00:00Z', ...over,
});

export const referralAction = (): ReferralAction => ({
  id: 'ra1', session_id: 's1', action: 'referred_psychologist', note: 'Discussed in clinic', recorded_by_name: 'Arjun Mehta',
  recorded_at: '2026-12-02T10:00:00Z', contact_name: 'Dr Iyer', contact_role: 'Psychologist',
});

export const detail = (over: Partial<SessionDetail> = {}): SessionDetail => ({
  session: session({ referral_flag: true, risk_item_flag: true, scales: [scale({ referral: true, score: 12, band_label: 'Moderate', band_level: 2 })] }),
  patient_name: 'Ritu Sharma', instrument_name: 'Patient Health Questionnaire', citation: 'Kroenke 2001',
  reasons: ['Total score is at the referral level'],
  responses: [
    { item_id: 'phq9_1', number: 1, text: 'Little interest or pleasure', scored: true, value: 1, answer_label: 'Several days' },
    { item_id: 'phq9_9', number: 9, text: 'Thoughts of hurting yourself', scored: true, value: 1, answer_label: 'Several days' },
  ],
  baseline: { session_id: 's0', completed_at: '2026-10-01T10:00:00Z', scales: [scale({ score: 15, band_label: 'Moderately severe', band_level: 3 })] },
  is_baseline: false, referral_actions: [], ...over,
});
