'use client';

import React, { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Search, X, Users, Calendar, CreditCard } from 'lucide-react';
import { usePatients } from '../../features/patients/api';
import { useInvoicesPage } from '../../features/billing/api';
import { invoiceSearchTerm } from './invoice-search';
import { canAccessModule, hasCapability, type ModuleVisibility, usePermissionSubscription } from '../../config/permissions';
import { Avatar, Badge, type BadgeTone } from '../ui/brand';
import { displayPhone } from '../../lib/phone';
import { formatPersonName } from '../../lib/person-name';

const STATUS_TONE: Record<string, BadgeTone> = { active: 'ok', inactive: 'neutral', discharged: 'info' };

const QUICK_ACTIONS: { label: string; href: string; module: keyof ModuleVisibility; icon: React.ElementType; tone: string }[] = [
  { label: 'Go to Patient Directory', href: '/patients', module: 'patients', icon: Users, tone: 'bg-logo-teal-wash text-logo-teal-ink' },
  { label: 'Go to Appointments Calendar', href: '/appointments', module: 'appointments', icon: Calendar, tone: 'bg-info-wash text-info' },
  { label: 'Go to Billing & Invoices', href: '/billing', module: 'billing', icon: CreditCard, tone: 'bg-grove-wash text-grove' },
];

/*
 * Restyled to the AV Suite theme. Quick actions now follow the same module
 * permissions as the sidebar (they used to offer Billing to every role), and
 * patient search only runs for roles with patients.view (L-29).
 */
export function CommandBar() {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState('');
  const router = useRouter();
  usePermissionSubscription(); // Decisions.md D-013
  const canSearchPatients = hasCapability('patients.view');
  // Only search while the palette is open, and only for roles that can view
  // patients. It used to call /patients on every page load (403 for staff
  // without patients.view, L-29).
  const patientQuery = usePatients(search, 1, 5, isOpen && canSearchPatients);
  const { data: response, isFetching } = patientQuery;
  // Paused = the device is offline, so the request was not even sent.
  const patientsFailed = !response && !isFetching && (patientQuery.isError || patientQuery.isPaused);
  const filteredPatients = response?.data || [];
  // Invoice numbers, only for people who may see invoices and only when the text looks
  // like one. Asked once the typing pauses, so a number costs one request, not one per key.
  const canSearchInvoices = canAccessModule('billing') && hasCapability('invoices.view');
  const typedInvoice = canSearchInvoices ? invoiceSearchTerm(search) : null;
  const [invoiceTerm, setInvoiceTerm] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setInvoiceTerm(typedInvoice), 400);
    return () => clearTimeout(timer);
  }, [typedInvoice]);
  const invoiceQuery = useInvoicesPage(
    { page: 1, pageSize: 5, search: invoiceTerm ?? '', filters: {} },
    isOpen && invoiceTerm !== null && invoiceTerm === typedInvoice,
  );
  const invoicesReady = invoiceTerm === typedInvoice && !invoiceQuery.isPlaceholderData;
  const invoices = (invoicesReady && invoiceQuery.data?.items) || [];
  const actions = QUICK_ACTIONS.filter((a) => canAccessModule(a.module));

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        setIsOpen((prev) => !prev);
      }
      if (e.key === 'Escape') {
        setIsOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  if (!isOpen) return null;

  const navigate = (path: string) => {
    router.push(path);
    setIsOpen(false);
    setSearch('');
  };

  const rowClass =
    'flex w-full cursor-pointer items-center gap-3 rounded-[9px] px-3 py-2 text-left max-md:min-h-10 text-sm text-ink-2 transition-colors hover:bg-canvas';

  return (
    <div className="modal-backdrop z-50" onClick={() => setIsOpen(false)}>
      <div
        className="modal-card w-full max-w-xl p-4"
        role="dialog"
        aria-modal="true"
        aria-label="Search"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Search Header */}
        <div className="flex items-center gap-3 border-b border-line pb-3">
          <Search className="h-5 w-5 text-slate-400" />
          <input
            type="text"
            placeholder={canSearchPatients ? (canSearchInvoices ? 'Patient name, phone or invoice number' : 'Search patients by name or phone...') : 'Jump to a page...'}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full bg-transparent text-sm text-ink placeholder:text-slate-400 focus:outline-none"
            autoFocus
          />
          <button
            onClick={() => setIsOpen(false)}
            aria-label="Close"
            className="cursor-pointer rounded-md p-1 text-slate-400 transition-colors hover:bg-canvas hover:text-ink max-md:p-3"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-80 space-y-4 overflow-y-auto py-3">
          {actions.length > 0 && (
            <div>
              <p className="mb-1 px-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-muted">Quick actions</p>
              <div className="space-y-0.5">
                {actions.map((a) => {
                  const Icon = a.icon;
                  return (
                    <button key={a.href} onClick={() => navigate(a.href)} className={rowClass}>
                      <span className={`grid h-7 w-7 place-items-center rounded-lg ${a.tone}`}>
                        <Icon className="h-4 w-4" />
                      </span>
                      <span className="font-medium">{a.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {typedInvoice && (
            <div>
              <p className="mb-1 px-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-muted">Invoices</p>
              {invoicesReady && invoiceQuery.isError ? (
                <p className="px-3 py-2 text-xs text-muted">
                  Could not load invoices.{' '}
                  <button type="button" onClick={() => invoiceQuery.refetch()} className="min-h-10 cursor-pointer font-semibold text-grove">
                    Try again
                  </button>
                </p>
              ) : !invoicesReady || invoiceQuery.isPending ? (
                <p className="px-3 py-2 text-xs text-muted">Searching...</p>
              ) : invoices.length === 0 ? (
                <p className="px-3 py-2 text-xs text-muted">No invoice has this number.</p>
              ) : (
                <div className="space-y-0.5">
                  {invoices.map((inv) => (
                    <button
                      key={inv.id}
                      onClick={() => navigate(`/billing?tab=invoices&inv_q=${encodeURIComponent(inv.invoice_number)}`)}
                      className={rowClass}
                    >
                      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-grove-wash text-grove">
                        <CreditCard className="h-4 w-4" />
                      </span>
                      <span className="shrink-0 font-semibold text-ink">{inv.invoice_number}</span>
                      <span className="min-w-0 text-xs text-muted [overflow-wrap:anywhere]">{inv.patient_name}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {canSearchPatients && (
            <div>
              <p className="mb-1 px-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-muted">
                Patients{patientsFailed ? '' : ` (${filteredPatients.length})`}
              </p>
              {patientsFailed ? (
                <p role="alert" className="px-3 py-2 text-xs text-muted">
                  Could not load patients.{' '}
                  <button type="button" onClick={() => patientQuery.refetch()} className="min-h-10 cursor-pointer font-semibold text-grove">
                    Try again
                  </button>
                </p>
              ) : filteredPatients.length === 0 ? (
                <p className="px-3 py-2 text-xs text-muted">
                  {isFetching ? 'Searching...' : search ? 'No patients match this search.' : 'Start typing to search patients.'}
                </p>
              ) : (
                <div className="space-y-0.5">
                  {filteredPatients.map((patient) => (
                    <button
                      key={patient.id}
                      onClick={() => navigate(`/patients/${patient.id}`)}
                      className={`${rowClass} justify-between`}
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <Avatar name={formatPersonName(null, patient.first_name, patient.last_name)} size={28} />
                        <span className="truncate font-semibold text-ink">
                          {formatPersonName(null, patient.first_name, patient.last_name)}
                        </span>
                        <span className="text-xs text-muted tabular-nums">{displayPhone(patient.phone)}</span>
                      </span>
                      <Badge tone={STATUS_TONE[patient.status] ?? 'neutral'} className="capitalize">
                        {patient.status}
                      </Badge>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer Hint */}
        <div className="flex items-center justify-between border-t border-line pt-2 text-[11px] text-muted">
          <span>
            Press <kbd className="rounded border border-line bg-canvas px-1.5 py-0.5 font-sans">⌘K</kbd> anywhere to open
          </span>
          <span>
            <kbd className="rounded border border-line bg-canvas px-1.5 py-0.5 font-sans">Esc</kbd> to close
          </span>
        </div>
      </div>
    </div>
  );
}
