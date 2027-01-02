/**
 * Audit rows in plain language (AUD-UI). The clinic screen says who did what to
 * which record and when; ids, payloads and action codes never reach it. AV
 * support reads the raw log in the Control Center.
 */
import { CANONICAL_CAPABILITIES } from '../../config/permissions';
import { formatMoney } from '../../lib/money';
import { ROLE_LABEL } from '../../lib/workspaces';
import { AuditLog } from '../../types/api';
import { lostReasonLabel } from '../leads/lostReasons';
import { DEFAULT_TOOL_LABELS } from '../users/tools';

export interface AuditChange {
  label: string;
  /** Missing for a plain fact (a reason, a count); then only `after` shows. */
  before?: string;
  after: string;
}

export interface AuditLine {
  /** A short name for the event, shown before the sentence (patient form events). */
  heading?: string;
  actor: string;
  /** What was done, continuing the actor's name. */
  action: string;
  /** The patient, when the sentence does not already name them. */
  patient: string | null;
  changes: AuditChange[];
}

type Details = Record<string, any>;

const IST = 'Asia/Kolkata';
const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const ISO_DATE_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

const dayMonth = new Intl.DateTimeFormat('en-IN', { timeZone: IST, day: 'numeric', month: 'short' });
const dayMonthYear = new Intl.DateTimeFormat('en-IN', { timeZone: IST, day: 'numeric', month: 'short', year: 'numeric' });
const clock = new Intl.DateTimeFormat('en-IN', { timeZone: IST, hour: 'numeric', minute: '2-digit', hour12: true });
const year = new Intl.DateTimeFormat('en-IN', { timeZone: IST, year: 'numeric' });

/** "3 Dec, 1:40 pm" in IST; the year is added once it is not the current one. */
export function auditTime(value: string, now: Date = new Date()): string {
  // The API sends UTC; a value without a zone must not be read as local time.
  const date = new Date(/(Z|[+-]\d{2}:?\d{2})$/.test(value) ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return '';
  const day = year.format(date) === year.format(now) ? dayMonth.format(date) : dayMonthYear.format(date);
  return `${day}, ${clock.format(date).toLowerCase()}`;
}

const FIELD_LABELS: Record<string, string> = {
  first_name: 'First name',
  last_name: 'Last name',
  name: 'Name',
  phone: 'Phone',
  email: 'Email',
  age: 'Age',
  date_of_birth: 'Date of birth',
  gender: 'Gender',
  chief_complaint: 'Chief complaint',
  referral_source: 'Referral source',
  status: 'Status',
  stage: 'Stage',
  source: 'Source',
  notes: 'Notes',
  lost_reason: 'Lost reason',
  lost_remark: 'Lost remark',
  assigned_to: 'Assigned to',
  therapist_id: 'Therapist',
  patient_id: 'Patient',
  appointment_id: 'Linked appointment',
  voided_by: 'Voided by',
  scheduled_at: 'Date and time',
  duration_minutes: 'Duration (minutes)',
  appointment_type: 'Appointment type',
  due_date: 'Due date',
  discount_amount: 'Discount',
  discount_percent: 'Discount %',
  discount_reason: 'Discount reason',
  tax_amount: 'Tax',
  tax_percent: 'Tax %',
  total_amount: 'Total',
  cancel_reason: 'Cancel reason',
  void_reason: 'Void reason',
  default_price: 'Price',
  price: 'Price',
  total_sessions: 'Sessions',
  validity_days: 'Valid for (days)',
  price_editable: 'Price can be edited',
  category: 'Category',
  active: 'Active',
  sort_order: 'Position in list',
  finalized: 'Finalised',
  address: 'Address',
  website: 'Website',
  display_doctor_name: 'Doctor name on reports',
  gstin: 'GSTIN',
  pincode: 'PIN code',
  branding_color: 'Brand colour',
  branding_logo_url: 'Clinic logo',
  logo_bg_mode: 'Logo background',
  code: 'Patient ID code',
};

const MONEY = new Set(['discount_amount', 'tax_amount', 'total_amount', 'default_price', 'price', 'amount']);
const PERCENT = new Set(['discount_percent', 'tax_percent']);
/** Fields holding a code word such as "follow_up"; free text is never rewritten. */
const CODED = new Set(['status', 'stage', 'source', 'category', 'gender', 'logo_bg_mode', 'appointment_type']);

const words = (value: string) => value.replace(/[_.]+/g, ' ').trim();
const capital = (value: string) => (value ? value.charAt(0).toUpperCase() + value.slice(1) : value);
const fieldLabel = (field: string) => FIELD_LABELS[field] ?? capital(words(field.replace(/_id$/, '')));
const role = (value: unknown) => ROLE_LABEL[String(value)] ?? capital(words(String(value ?? '')));
const money = (value: unknown) => formatMoney(String(value ?? '0'));
const percent = (value: unknown) => `${Number(value)}%`;
const positive = (value: unknown) => Number(value) > 0;
const instrument = (value: unknown) =>
  String(value) === 'all' ? 'All questionnaires' : String(value).toUpperCase().replace(/^(PHQ|GAD)[-_]?(\d)/, '$1-$2');

/** One stored value as text a clinic owner can read. */
export function plainValue(field: string, value: unknown, names: Record<string, string> = {}): string {
  if (value === null || value === undefined || value === '') return 'empty';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length ? value.map((v) => plainValue(field, v, names)).join(', ') : 'none';
  if (typeof value === 'object') return 'updated';
  const text = String(value);
  if (names[text]) return names[text];
  if (text.startsWith('data:')) return 'new image';
  if (MONEY.has(field)) return money(text);
  if (PERCENT.has(field)) return percent(text);
  if (field === 'lost_reason') return lostReasonLabel(text);
  if (field === 'role') return role(text);
  if (ISO_DATE_TIME.test(text)) return auditTime(text);
  if (ISO_DATE.test(text)) return dayMonthYear.format(new Date(`${text}T12:00:00Z`));
  const readable = CODED.has(field) ? capital(words(text)) : text;
  const clean = readable.replace(UUID, 'another record');
  return clean.length > 200 ? `${clean.slice(0, 200)}…` : clean;
}

function pairChanges(changes: unknown, names: Record<string, string>): AuditChange[] {
  if (!changes || typeof changes !== 'object') return [];
  return Object.entries(changes as Record<string, unknown>)
    .filter((entry): entry is [string, unknown[]] => Array.isArray(entry[1]) && entry[1].length === 2)
    .map(([field, [before, after]]) => ({
      label: fieldLabel(field),
      before: plainValue(field, before, names),
      after: plainValue(field, after, names),
    }));
}

const fact = (label: string, after: unknown): AuditChange[] =>
  after === null || after === undefined || after === '' ? [] : [{ label, after: String(after).replace(UUID, 'another record') }];

const fieldList = (fields: unknown) =>
  Array.isArray(fields) ? fields.map((f) => fieldLabel(String(f)).toLowerCase()).join(', ') : '';

const capabilityLabel = (key: unknown) =>
  CANONICAL_CAPABILITIES.find((c) => c.key === key)?.label ?? capital(words(String(key ?? 'a permission')));
const SCOPE: Record<string, string> = { none: 'No access', own: 'Own records only', all: 'All records' };

function toolChanges(details: Details): { changes: AuditChange[]; summary: string } {
  const before: Details = details.tools_before ?? {};
  const after: Details = details.tools_after ?? {};
  const changes: AuditChange[] = [];
  const on: string[] = [];
  const off: string[] = [];
  for (const key of Object.keys(after)) {
    if (!!before[key] === !!after[key]) continue;
    const label = (DEFAULT_TOOL_LABELS as Record<string, string>)[key] ?? capital(words(key.replace(/-/g, ' ')));
    changes.push({ label, before: before[key] ? 'On' : 'Off', after: after[key] ? 'On' : 'Off' });
    (after[key] ? on : off).push(label);
  }
  const summary = [on.length ? `${on.join(', ')} on` : '', off.length ? `${off.join(', ')} off` : ''].filter(Boolean).join('; ');
  return { changes, summary };
}

const EXPORTS: Record<string, string> = { lead: 'leads', leads: 'leads', patient: 'patients', patients: 'patients', invoice: 'invoices', invoices: 'invoices' };
const AETHER_TOOLS: Record<string, string> = {
  help: 'Clinic help',
  pubmed: 'Research lookup',
  appointments: 'Appointments overview',
};
const AETHER_OUTCOMES: Record<string, string> = {
  success: 'Completed',
  refused: 'Declined',
  failure: 'Could not complete',
};

function aetherToolLabel(details: Details): string | null {
  const toolKey = typeof details.tool_key === 'string' ? details.tool_key : '';
  return toolKey && Object.hasOwn(AETHER_TOOLS, toolKey) ? AETHER_TOOLS[toolKey] : null;
}

function aetherToolChanges(details: Details): AuditChange[] {
  const outcome = typeof details.outcome === 'string' ? details.outcome : '';
  const outcomeLabel = outcome
    ? (Object.hasOwn(AETHER_OUTCOMES, outcome) ? AETHER_OUTCOMES[outcome] : 'Recorded')
    : null;
  return [
    ...fact('Task', aetherToolLabel(details)),
    ...fact('Result', outcomeLabel),
  ];
}

/** The filters a leads CSV was downloaded with, in the words of the Leads screen. */
function leadFilterText(filters: Record<string, string | undefined>, names: Record<string, string>): string {
  const day = (value: string) => plainValue('date', value);
  const parts: string[] = [];
  if (filters.search) parts.push(`Search: ${plainValue('search', filters.search)}`);
  if (filters.stage) parts.push(`Stage: ${plainValue('stage', filters.stage)}`);
  if (filters.source) parts.push(`Source: ${plainValue('source', filters.source)}`);
  if (filters.assigned_to) parts.push(`Assigned to: ${names[filters.assigned_to] ?? 'a team member'}`);
  if (filters.start_date) parts.push(`Created from: ${day(filters.start_date)}`);
  if (filters.end_date) parts.push(`Created up to: ${day(filters.end_date)}`);
  return parts.join(', ');
}

export function describeAudit(log: AuditLog): AuditLine {
  const d: Details = log.details ?? {};
  const c = log.context;
  const names = c?.names ?? {};
  const actor = c?.actor ?? 'Someone';
  const patient = c?.patient ?? null;
  const record = c?.record ?? null;
  const target = c?.target ?? null;

  const who = patient ?? 'a patient';
  const user = target ?? 'a user';
  const invoice = record ? `invoice ${record}` : 'an invoice';
  const rx = record ? `prescription ${record}` : 'a prescription';
  const lead = record ? `lead ${record}` : 'a lead';
  const item = record ? `fee list item "${record}"` : 'a fee list item';
  const pack = record ? `package "${record}"` : 'a package';
  const contact = record ? `referral contact ${record}` : 'a referral contact';
  const forWho = patient ? ` for ${patient}` : '';
  const ofWho = patient ? ` of ${patient}` : '';

  let changes = pairChanges(d.changes, names);
  // Set by sentences that already name the patient.
  let named = false;
  const withPatient = (text: string) => {
    named = !!patient;
    return text;
  };
  let heading: string | undefined;
  const sentence = (): string => {
    switch (`${log.entity_type}:${log.action}`) {
      case 'patient:create':
        return withPatient(`added patient ${patient ?? ''}`.trim());
      case 'patient:view':
        return withPatient(`opened the record of ${who}`);
      case 'patient:update':
        return withPatient(`edited the record of ${who}`);
      case 'patient:delete':
        return withPatient(`deleted patient ${patient ?? ''}`.trim());

      case 'user:create':
        changes = [...fact('Role', d.role ? role(d.role) : null), ...fact('Tools', (d.tools ?? []).map((k: string) => (DEFAULT_TOOL_LABELS as Record<string, string>)[k] ?? words(k)).join(', '))];
        return d.returned ? `added user ${user} again (earlier account)` : `added user ${user}`;
      case 'user:password_change':
        changes = fact('Note', d.forced_first_change ? 'Replaced the temporary password' : null);
        return 'changed their own password';
      case 'user:password_reset':
        changes = [...fact('Account', d.target_email), ...fact('Role', d.target_role ? role(d.target_role) : null)];
        return `reset the password of ${user}`;
      case 'user:password_change_failed':
        return 'entered a wrong current password while changing it';
      case 'user:login_failed':
        changes = fact('Email used', d.email);
        return 'had a failed sign-in (wrong password)';
      case 'users:delete_user':
        changes = [...fact('Email', d.deleted_user_email), ...fact('Role', d.deleted_user_role ? role(String(d.deleted_user_role).replace('UserRole.', '').toLowerCase()) : null)];
        return `removed user ${user}`;
      case 'user_permissions:set_tool_access': {
        const tools = toolChanges(d);
        changes = tools.changes;
        return `changed tool access for ${user}${tools.summary ? `: ${tools.summary}` : ''}`;
      }
      case 'user_permissions:set_access': {
        const items: Details[] = Array.isArray(d.access) ? d.access : [];
        const state: Record<string, string> = { on: 'On', off: 'Off', partial: 'Partly on' };
        changes = items.map((i) => ({ label: String(i.label), before: state[i.before] ?? 'Off', after: state[i.after] ?? 'Off' }));
        return d.standard ? `applied the standard access for ${user}` : `changed the access of ${user}`;
      }
      case 'user_permissions:grant_permission': {
        const scope = SCOPE[d.scope] ?? words(String(d.scope ?? ''));
        changes = [{ label: capabilityLabel(d.capability_key), after: scope }];
        return `set the permission "${capabilityLabel(d.capability_key)}" of ${user} to ${scope}`;
      }
      case 'user_permissions:revoke_permission':
        return `removed the custom permission "${capabilityLabel(d.capability_key)}" of ${user} (back to the role default)`;

      case 'appointment:create':
      case 'appointment:update':
      case 'appointment:cancel': {
        const verb = { create: 'booked', update: 'changed', cancel: 'cancelled' }[log.action as 'create' | 'update' | 'cancel'];
        const when = c?.scheduled_at ? ` (${auditTime(c.scheduled_at)})` : '';
        return withPatient(`${verb} an appointment${forWho}${when}`);
      }

      case 'lead:create':
        return `added ${lead}`;
      case 'lead:update':
        if (d.old_stage && d.new_stage) return `moved ${lead} from ${words(d.old_stage)} to ${words(d.new_stage)}`;
        return `edited ${lead}`;
      case 'lead:convert':
        return withPatient(`converted ${lead} to a patient${patient ? `, ${patient}` : ''}`);
      case 'lead:delete':
        return `deleted ${lead}`;

      case 'invoice:create': {
        const discount = c?.discount;
        if (!discount) return `created ${invoice}`;
        changes = [
          { label: 'Discount', after: discount.percent ? `${percent(discount.percent)} (${money(discount.amount)})` : money(discount.amount) },
          ...fact('Reason', discount.reason),
          ...fact('Invoice total', d.total_amount ? money(d.total_amount) : null),
        ];
        return `gave ${discount.percent && positive(discount.percent) ? percent(discount.percent) : money(discount.amount)} discount on ${invoice}`;
      }
      case 'invoice:update': {
        const diff: Details = d.changes ?? {};
        if (diff.status?.[1] === 'cancelled') {
          if (!diff.cancel_reason) changes = [...changes, ...fact('Reason', d.cancel_reason)];
          return `cancelled ${invoice}`;
        }
        if (diff.discount_amount) {
          if (d.discount_reason && !diff.discount_reason) changes = [...changes, ...fact('Discount reason', d.discount_reason)];
          const [before, after] = diff.discount_amount;
          if (!positive(after)) return `removed the discount on ${invoice}`;
          const rate = diff.discount_percent?.[1];
          const size = rate && positive(rate) ? percent(rate) : money(after);
          return positive(before) ? `changed the discount on ${invoice} to ${size}` : `gave ${size} discount on ${invoice}`;
        }
        return `edited ${invoice}`;
      }
      case 'invoice:delete':
        return `deleted ${invoice}`;
      case 'invoice:download':
        if (d.kind === 'receipt') return `downloaded ${target ? `receipt ${target}` : 'a receipt'} of ${invoice}`;
        return `downloaded ${invoice}`;

      case 'payment:create':
        return `recorded a payment${d.amount ? ` of ${money(d.amount)}` : ''}${record ? ` (receipt ${record})` : ''} on ${target ? `invoice ${target}` : 'an invoice'}`;
      case 'payment:void':
        changes = [
          ...fact('Reason', d.reason),
          ...(Array.isArray(d.invoice_paid_amount)
            ? [{ label: 'Paid on the invoice', before: money(d.invoice_paid_amount[0]), after: money(d.invoice_paid_amount[1]) }]
            : []),
          ...changes.filter((x) => x.label === 'Status'),
        ];
        return `voided ${record ? `receipt ${record}` : 'a payment'}${d.amount ? ` (${money(d.amount)})` : ''} on ${target ? `invoice ${target}` : 'an invoice'}`;

      case 'appointment_request:form_received':
        heading = 'Patient form received';
        changes = [
          ...fact('Visit date asked', d.visit_date ? plainValue('visit_date', d.visit_date) : 'Not given'),
          ...fact('Documents', d.documents),
        ];
        return `sent the patient form${record ? ` (${record})` : ''}`;
      case 'appointment_request:form_patient_added':
        heading = 'Patient added from form';
        return withPatient(`added ${who} from the patient form`);
      case 'appointment_request:form_linked':
        heading = `Form linked to ${who}`;
        return withPatient(`linked the patient form to ${who}`);
      case 'appointment_request:form_declined':
        heading = 'Form declined';
        changes = fact('Documents removed', d.documents_removed);
        return `declined the patient form${record ? ` of ${record}` : ''}`;
      case 'appointment_request:download':
        return `downloaded a document from a patient form${record ? ` (${record})` : ''}`;
      case 'document:form_document_added':
        heading = 'Document added from form';
        return withPatient(`added a document${d.category ? ` (${words(String(d.category))})` : ''}${forWho}`);

      case 'document:upload':
      case 'document:download':
      case 'document:delete': {
        const verb = { upload: 'uploaded', download: 'downloaded', delete: 'deleted' }[log.action as 'upload' | 'download' | 'delete'];
        const kind = record ?? d.category;
        return withPatient(`${verb} a document${kind ? ` (${words(String(kind))})` : ''}${ofWho}`);
      }

      case 'prescription:create':
        changes = fact('Exercises', d.item_count);
        return withPatient(`created ${rx}${forWho}`);
      case 'prescription:update':
        changes = [
          ...(Array.isArray(d.status) ? [{ label: 'Status', before: plainValue('status', d.status[0]), after: plainValue('status', d.status[1]) }] : []),
          ...fact('Changed', fieldList(d.fields)),
          ...fact('Exercises', d.item_count),
        ];
        return withPatient(`edited ${rx}${forWho}`);
      case 'prescription:delete':
        return withPatient(`deleted ${rx}${forWho}`);
      case 'prescription:generate_pdf':
        return withPatient(`prepared the PDF of ${rx}${forWho}`);
      case 'prescription:download':
        return withPatient(`downloaded ${rx}${forWho}`);

      case 'soap_assessment:create':
      case 'soap_assessment:update':
      case 'soap_assessment:delete':
      case 'treatment_session:create':
      case 'treatment_session:update':
      case 'treatment_session:delete': {
        const what = log.entity_type === 'soap_assessment' ? 'a SOAP note' : 'a treatment session';
        const locked = Array.isArray(d.finalized) && !d.finalized[0] && d.finalized[1];
        const verb = log.action === 'create' ? 'added' : log.action === 'delete' ? 'deleted' : locked ? 'finalised' : 'edited';
        changes = fact('Changed', fieldList(d.fields));
        return withPatient(`${verb} ${what}${forWho}`);
      }

      case 'fee_item:create':
        changes = d.default_price !== undefined ? fact('Price', money(d.default_price)) : [];
        return `added ${item}`;
      case 'fee_item:update':
        return `edited ${item}`;
      case 'fee_item:delete':
        return `removed ${item}`;

      case 'package:create':
      case 'package:delete':
        changes = [...fact('Sessions', d.total_sessions), ...fact('Price', d.price !== undefined ? money(d.price) : null), ...fact('Valid for (days)', d.validity_days)];
        return `${log.action === 'create' ? 'added' : 'deleted'} ${pack}`;
      case 'package:update': {
        // The form asks "Offer this package on new invoices", so the log answers in the same words.
        const offered = d.changes?.status;
        changes = [
          ...changes.filter((x) => x.label !== 'Status'),
          ...(Array.isArray(offered) ? [{ label: 'Offered on new invoices', before: offered[0] === 'active' ? 'Yes' : 'No', after: offered[1] === 'active' ? 'Yes' : 'No' }] : []),
        ];
        return `edited ${pack}`;
      }

      case 'clinic:create':
        changes = [...fact('Patient ID code', d.code), ...fact('Owner', d.owner_email)];
        return 'set up this clinic';
      case 'clinic:update':
        if (!d.changes) {
          // This row stores the new values only; the old ones were not recorded.
          changes = Object.entries(d)
            .filter(([key]) => key !== 'by')
            .map(([key, value]) => ({ label: fieldLabel(key), after: key === 'branding_logo_url' ? (value ? 'new image' : 'removed') : plainValue(key, value, names) }));
        }
        if (d.changes?.code) return "changed the clinic's Patient ID code";
        return 'changed the clinic settings';

      case 'psychosocial_assignment:psychosocial.assigned':
        changes = fact('Questionnaires', (d.instruments ?? []).map(instrument).join(', '));
        return withPatient(`sent a psychosocial questionnaire to ${who}`);
      case 'psychosocial_assignment:psychosocial.cancelled':
        return withPatient(`cancelled a psychosocial questionnaire${forWho}`);
      case 'psychosocial_assignment:psychosocial.link_reissued':
        return withPatient(`created a new questionnaire link${forWho}`);
      case 'psychosocial_assignment:psychosocial.new_link_requested':
      case 'psychosocial_session:psychosocial.new_link_requested':
        return withPatient(`asked for a new screening link${forWho}`);
      case 'psychosocial_assignment:psychosocial.new_link_approved':
      case 'psychosocial_session:psychosocial.new_link_approved':
        return withPatient(`approved a new screening link${forWho}`);
      case 'psychosocial_assignment:psychosocial.new_link_declined':
      case 'psychosocial_session:psychosocial.new_link_declined':
        return withPatient(`declined a new screening link${forWho}`);
      case 'psychosocial_assignment:psychosocial.consent_granted':
        return withPatient(`gave consent for a questionnaire${patient ? ` (${patient})` : ''}`);
      case 'psychosocial_assignment:psychosocial.consent_withdrawn':
        return withPatient(`withdrew consent${patient ? ` (${patient})` : ''}`);
      case 'psychosocial_session:psychosocial.completed':
        changes = d.instrument ? fact('Questionnaire', instrument(d.instrument)) : [];
        return withPatient(`completed a questionnaire${patient ? ` (${patient})` : ''}`);
      case 'psychosocial_session:psychosocial.result_viewed':
        return withPatient(`viewed a questionnaire result of ${who}`);
      case 'psychosocial_session:psychosocial.referral_logged':
        return withPatient(`logged a referral${forWho}`);
      case 'patient:psychosocial.schedule_set':
        changes = [...fact('Questionnaires', (d.instruments ?? []).map(instrument).join(', ')), ...fact('Repeats every (days)', d.interval_days)];
        return withPatient(`set a repeat questionnaire${forWho}`);
      case 'psychosocial_schedule:psychosocial.schedule_stopped':
        changes = d.instrument ? fact('Questionnaire', instrument(d.instrument)) : [];
        return withPatient(`stopped a repeat questionnaire${forWho}`);
      case 'patient:psychosocial.data_deleted':
        changes = [
          ...fact('Questionnaires deleted', d.screeners),
          ...fact('Links deleted', d.links),
          ...fact('Referral entries deleted', d.referral_actions),
          ...fact('Repeat schedules deleted', d.schedules),
          ...fact('Consent records deleted', d.consent_records),
        ];
        return withPatient(`deleted the psychosocial data of ${who}`);
      case 'patient:psychosocial.report_generated':
        changes = fact('Questionnaires in the report', d.sessions);
        return withPatient(`downloaded the psychosocial report of ${who}`);
      case 'clinic:psychosocial.aggregates_exported':
        changes = [
          ...fact('From', d.from ? plainValue('from', d.from) : null),
          ...fact('To', d.to ? plainValue('to', d.to) : null),
          ...fact('Questionnaire', d.instrument ? instrument(d.instrument) : null),
        ];
        return 'exported the anonymised psychosocial statistics';
      case 'psychosocial_consent_request:psychosocial.reconsent_requested':
        return withPatient(`asked ${who} to give consent again`);
      case 'psychosocial_consent_request:psychosocial.reconsent_granted':
        return withPatient(`gave consent again${patient ? ` (${patient})` : ''}`);
      case 'psychosocial_consent_request:psychosocial.reconsent_declined':
        return withPatient(`declined to give consent again${patient ? ` (${patient})` : ''}`);
      case 'psychosocial_shared_report:psychosocial.report_shared':
        return withPatient(`shared a psychosocial report${patient ? ` with ${patient}` : ''}`);
      case 'psychosocial_shared_report:psychosocial.report_revoked':
        return withPatient(`withdrew a shared psychosocial report${forWho}`);
      case 'psychosocial_shared_report:psychosocial.report_opened':
        return withPatient(`opened a shared psychosocial report${forWho}`);
      case 'psychosocial_shared_report:psychosocial.report_locked':
        return withPatient(`had a shared psychosocial report locked after wrong tries${forWho}`);
      case 'psychosocial_referral_contact:psychosocial.referral_contact_created':
        return `added ${contact}`;
      case 'psychosocial_referral_contact:psychosocial.referral_contact_updated':
        changes = fact('Changed', fieldList(d.fields));
        return `edited ${contact}`;
      case 'psychosocial_referral_contact:psychosocial.referral_contact_archived':
        return `archived ${contact}`;
      case 'psychosocial_referral_contact:psychosocial.referral_contact_restored':
        return `restored ${contact}`;
      case 'psychosocial_clinic_setting:psychosocial.settings_updated':
        changes = [{
          label: `${d.instrument_id ? instrument(d.instrument_id) : 'Questionnaire'} repeat (weeks)`,
          before: plainValue('weeks', d.default_repeat_weeks_before),
          after: plainValue('weeks', d.default_repeat_weeks_after),
        }];
        return 'changed the psychosocial repeat setting';

      case 'marketplace_product:product_installed':
      case 'marketplace_product:product_enabled':
      case 'marketplace_product:product_disabled':
        return `${{ product_installed: 'added', product_enabled: 'switched on', product_disabled: 'switched off' }[log.action as 'product_installed']} the product ${words(String(d.product_key ?? '').replace(/-/g, ' '))}`.trim();
      case 'marketplace_bundle:bundle_installed':
        return `added the bundle ${words(String(d.bundle_key ?? '').replace(/-/g, ' '))}`.trim();
    }
    if (
      `${log.entity_type}:${log.action}` === 'assistant_tool:aether.tool_execution' ||
      log.action === 'aether_tool_execution' ||
      log.action === 'aether.tool_execution'
    ) {
      const task = aetherToolLabel(d);
      heading = 'Assistant activity';
      changes = aetherToolChanges(d);
      return task ? `used the assistant: ${task}` : 'used the assistant';
    }
    if (log.action === 'export' && (log.entity_type === 'lead' || log.entity_type === 'leads')) {
      const used = (d.filters ?? {}) as Record<string, string | undefined>;
      const count = typeof d.row_count === 'number' ? d.row_count : null;
      changes = fact('Filter', leadFilterText(used, names) || 'None');
      return count === null ? 'exported leads' : `exported ${count} ${count === 1 ? 'lead' : 'leads'}`;
    }
    if (log.action === 'export') {
      changes = fact('Rows', d.row_count);
      return `exported ${EXPORTS[log.entity_type] ?? words(log.entity_type)}`;
    }
    // An action added after this screen was written: still readable, never raw ids.
    changes = pairChanges(d.changes, names);
    return `${words(log.action)}: ${words(log.entity_type)}`.replace(UUID, '');
  };

  const action = sentence();
  return { heading, actor, action, patient: named ? null : patient, changes };
}
