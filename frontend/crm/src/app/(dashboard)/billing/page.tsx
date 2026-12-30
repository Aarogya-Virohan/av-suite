'use client';

import React, { useState } from 'react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { AppShell } from '../../../components/layout/AppShell';
import { DataTable, Column } from '../../../components/ui/DataTable';
import {
  cancelBlockReason,
  useCancelInvoice,
  usePackages,
  usePaymentsPage,
  useInvoicesPage,
  useBillingTotal,
  useVoidPayment,
  VOID_REASON_MIN,
} from '../../../features/billing/api';
import { ReasonSlideOver } from '../../../features/billing/components/ReasonSlideOver';
import { toast } from 'sonner';
import { CreateInvoiceSlideOver } from '../../../features/billing/components/CreateInvoiceSlideOver';
import { RecordPaymentSlideOver } from '../../../features/billing/components/RecordPaymentSlideOver';
import { InvoicePreviewModal } from '../../../features/billing/components/InvoicePreviewModal';
import { PackageSlideOver } from '../../../features/billing/components/PackageSlideOver';
import { LoadError, loadFailed } from '../../../features/billing/components/LoadError';
import { formatDayTime, hasReceipt, invoiceStatusLabel, invoiceStatusQuery } from '../../../features/billing/labels';
import { Invoice, Payment, Package, InvoiceStatus } from '../../../types/api';
import { Plus, CreditCard, FileText, Package as PackageIcon, Eye, Printer, Ban, Undo2, Pencil } from 'lucide-react';
import { canAccessModule, hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { ClampedName } from '../../../components/ui/ClampedName';
import { Avatar, Badge, type BadgeTone, Button, PageHeader, SegmentGroup, SegmentTab } from '../../../components/ui/brand';
import { formatMoney } from '../../../lib/money';
import { cn } from '../../../lib/cn';
import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { DateRangeFilter, FilterSelect, ListToolbar, SortControl } from '../../../components/ui/ListControls';

type TabKey = 'invoices' | 'payments' | 'packages';

/** API money fields are Decimal strings; older code paths may still pass numbers. */
const money = (value: number | string | null | undefined) => formatMoney(value == null ? '0' : String(value));

const INVOICE_TONE: Record<InvoiceStatus, BadgeTone> = {
  paid: 'ok',
  partial: 'warn',
  unpaid: 'danger',
  overdue: 'danger',
  issued: 'info',
  draft: 'neutral',
  cancelled: 'neutral',
};

const SMALL_ACTION =
  'inline-flex h-8 max-md:h-10 cursor-pointer items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold transition-colors';

const PAGE_SIZES = [5, 10, 25, 50, 75] as const;

const INVOICE_LIST: ListStateConfig = {
  prefix: 'inv',
  sorts: ['issue_date', 'created', 'modified', 'invoice_number', 'patient', 'amount', 'paid', 'status'],
  defaultSort: 'issue_date',
  defaultOrder: 'desc',
  orderFor: { issue_date: 'desc', created: 'desc', modified: 'desc', invoice_number: 'desc', patient: 'asc', amount: 'desc', paid: 'desc', status: 'asc' },
  filters: {
    status: ['draft', 'issued', 'unpaid', 'partial', 'paid', 'overdue', 'cancelled'],
    start_date: null,
    end_date: null,
  },
  pageSizes: PAGE_SIZES,
  defaultSize: 10,
};
const INVOICE_SORT_OPTIONS = [
  { value: 'issue_date', label: 'Issue date' },
  { value: 'created', label: 'Date created' },
  { value: 'modified', label: 'Date modified' },
  { value: 'invoice_number', label: 'Invoice number' },
  { value: 'patient', label: 'Patient name' },
  { value: 'amount', label: 'Amount' },
  { value: 'paid', label: 'Amount paid' },
  { value: 'status', label: 'Status' },
];
const INVOICE_STATUS_OPTIONS = [
  { value: 'draft', label: 'Draft' },
  { value: 'unpaid', label: 'Unpaid' },
  { value: 'partial', label: 'Partly paid' },
  { value: 'paid', label: 'Paid' },
  { value: 'overdue', label: 'Overdue' },
  { value: 'cancelled', label: 'Cancelled' },
];

const PAYMENT_LIST: ListStateConfig = {
  prefix: 'pay',
  sorts: ['payment_date', 'created', 'modified', 'receipt_number', 'patient', 'amount', 'method', 'status'],
  defaultSort: 'payment_date',
  defaultOrder: 'desc',
  orderFor: { payment_date: 'desc', created: 'desc', modified: 'desc', receipt_number: 'desc', patient: 'asc', amount: 'desc', method: 'asc', status: 'asc' },
  filters: {
    method: ['cash', 'upi', 'card', 'bank_transfer', 'insurance', 'other'],
    status: ['pending', 'completed', 'voided', 'refunded'],
    start_date: null,
    end_date: null,
  },
  pageSizes: PAGE_SIZES,
  defaultSize: 10,
};
const PAYMENT_SORT_OPTIONS = [
  { value: 'payment_date', label: 'Payment date' },
  { value: 'created', label: 'Date created' },
  { value: 'modified', label: 'Date modified' },
  { value: 'receipt_number', label: 'Receipt number' },
  { value: 'patient', label: 'Patient name' },
  { value: 'amount', label: 'Amount' },
  { value: 'method', label: 'Method' },
  { value: 'status', label: 'Status' },
];
const PAYMENT_METHOD_OPTIONS = [
  { value: 'cash', label: 'Cash' },
  { value: 'upi', label: 'UPI' },
  { value: 'card', label: 'Card' },
  { value: 'bank_transfer', label: 'Bank transfer' },
  { value: 'insurance', label: 'Insurance' },
  { value: 'other', label: 'Other' },
];
const PAYMENT_STATUS_OPTIONS = [
  { value: 'pending', label: 'Pending' },
  { value: 'completed', label: 'Received' },
  { value: 'voided', label: 'Voided' },
  { value: 'refunded', label: 'Refunded' },
];

const METHOD_LABEL: Record<string, string> = Object.fromEntries(PAYMENT_METHOD_OPTIONS.map((o) => [o.value, o.label]));

/** Avatar and name. On a computer a long name takes the room that is left (two lines, full name in the tooltip); on a phone or tablet, without a tooltip, it is written out. */
function PatientCell({ name }: { name: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <Avatar name={name} size={30} />
      <ClampedName name={name} className="font-medium text-ink md:min-w-26 max-lg:[&>span]:line-clamp-none" />
    </div>
  );
}

const TAB_KEYS = ['invoices', 'payments', 'packages'] as const;

// useSearchParams (sort, filters and tab live in the URL) needs a Suspense
// boundary for the production build.
export default function BillingPage() {
  return (
    <React.Suspense fallback={null}>
      <BillingPageContent />
    </React.Suspense>
  );
}

function BillingPageContent() {
  usePermissionSubscription(); // see Decisions.md D-013
  const isAllowed = canAccessModule('billing');
  const canViewInvoices = hasCapability('invoices.view');
  const canViewPayments = hasCapability('payments.view');
  const canViewPackages = hasCapability('packages.view');
  // The backend enforces these; the buttons are hidden so a role without them
  // does not open a form that can only fail (Decisions.md L-9).
  const canCreateInvoice = hasCapability('invoices.create');
  const canRecordPayment = hasCapability('payments.record');
  // CRM-4: cancel = invoices.edit, void = payments.delete (same as the server).
  const canCancelInvoice = hasCapability('invoices.edit');
  const canAddPackage = hasCapability('packages.create');
  const canEditPackage = hasCapability('packages.edit');
  const canVoidPayment = hasCapability('payments.delete');
  const [cancelTarget, setCancelTarget] = useState<Invoice | null>(null);
  const [voidTarget, setVoidTarget] = useState<Payment | null>(null);
  const cancelInvoice = useCancelInvoice();
  const voidPayment = useVoidPayment();

  // The default tab is derived on every render, not frozen into useState:
  // capabilities can arrive after the first render, and freezing them made
  // admins land on the (empty) package tab.
  const tabs: { key: TabKey; label: string; icon: React.ElementType; visible: boolean }[] = [
    { key: 'invoices', label: 'Invoices', icon: FileText, visible: canViewInvoices },
    { key: 'payments', label: 'Payments Log', icon: CreditCard, visible: canViewPayments },
    { key: 'packages', label: 'Package Catalog', icon: PackageIcon, visible: canViewPackages },
  ];
  const visibleTabs = tabs.filter((t) => t.visible);
  // The tab is in the URL too (?tab=payments), next to each list's own sort and filters.
  const router = useRouter();
  const pathname = usePathname();
  const urlParams = useSearchParams();
  const tabParam = urlParams.get('tab');
  const selectedTab: TabKey | null = (TAB_KEYS as readonly string[]).includes(tabParam ?? '') ? (tabParam as TabKey) : null;
  const setSelectedTab = (key: TabKey) => {
    const next = new URLSearchParams(urlParams.toString());
    next.set('tab', key);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };
  const activeTab: TabKey | null =
    selectedTab && visibleTabs.some((t) => t.key === selectedTab) ? selectedTab : visibleTabs[0]?.key ?? null;

  const [isInvoiceOpen, setIsInvoiceOpen] = useState(false);
  const [isPaymentOpen, setIsPaymentOpen] = useState(false);
  const [editingPackage, setEditingPackage] = useState<Package | 'new' | null>(null);

  // Preview Modal state
  const [previewInvoice, setPreviewInvoice] = useState<Invoice | null>(null);
  const [previewMode, setPreviewMode] = useState<'invoice' | 'receipt'>('invoice');

  // The preview is a modal without its own route, so the browser Back button
  // used to leave Billing (founder feedback C-12). Opening it now adds a
  // history entry, Back closes the modal, and closing it pops that entry.
  // Next's own history state is copied, otherwise the App Router reloads the
  // page on popstate.
  const openPreview = (inv: Invoice, mode: 'invoice' | 'receipt') => {
    setPreviewInvoice(inv);
    setPreviewMode(mode);
    window.history.pushState({ ...(window.history.state ?? {}), avInvoicePreview: true }, '');
  };
  const closePreview = () => {
    if (window.history.state?.avInvoicePreview) window.history.back();
    else setPreviewInvoice(null);
  };
  React.useEffect(() => {
    const onPop = () => {
      if (!window.history.state?.avInvoicePreview) setPreviewInvoice(null);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  // Invoices and payments are server-paged. Sort, filters, search and page are
  // in the URL (inv_* / pay_*), and the server sorts and filters every row, not
  // just the loaded page.
  const invList = useListState(INVOICE_LIST);
  const payList = useListState(PAYMENT_LIST);
  const invoicesQuery = useInvoicesPage(
    {
      page: invList.state.page,
      pageSize: invList.state.size,
      search: invList.state.q,
      sort: invList.state.sort,
      order: invList.state.order,
      filters: { ...invList.state.filters, ...invoiceStatusQuery(invList.state.filters.status) },
    },
    canViewInvoices,
  );
  const paymentsQuery = usePaymentsPage(
    {
      page: payList.state.page,
      pageSize: payList.state.size,
      search: payList.state.q,
      sort: payList.state.sort,
      order: payList.state.order,
      filters: payList.state.filters,
    },
    canViewPayments,
  );
  const invoices = invoicesQuery.data?.items ?? [];
  const payments = paymentsQuery.data?.items ?? [];
  const isLoadingInvoices = invoicesQuery.isLoading;
  const isLoadingPayments = paymentsQuery.isLoading;
  const { data: invoiceTotal } = useBillingTotal('invoices', canViewInvoices);
  const { data: paymentTotal } = useBillingTotal('payments', canViewPayments);
  const packagesQuery = usePackages(canViewPackages);
  const packages = packagesQuery.data ?? [];
  // Names come with each invoice and payment from the API, so every row has
  // one (this replaced the first-100-patients lookup, Decisions.md L-8).
  const getPatientName = (row: { patient_id: string; patient_name?: string | null }) =>
    row.patient_name?.trim() || 'Unnamed patient';

  // Not known (yet): a dash, never a 0 that looks like a real number.
  const counts: Record<TabKey, number | undefined> = {
    invoices: invoiceTotal,
    payments: paymentTotal,
    packages: packagesQuery.data?.length,
  };

  if (!isAllowed) {
    return <AccessRestricted />;
  }

  const invoiceColumns: Column<Invoice>[] = [
    {
      key: 'invoice_number',
      header: 'Invoice',
      sortKey: 'invoice_number',
      render: (inv) => <span className="whitespace-nowrap font-semibold text-ink">{inv.invoice_number}</span>,
    },
    {
      key: 'patient',
      header: 'Patient',
      sortKey: 'patient',
      render: (inv) => <PatientCell name={getPatientName(inv)} />,
    },
    {
      key: 'total_amount',
      header: 'Total',
      sortKey: 'amount',
      render: (inv) => <span className="whitespace-nowrap tabular-nums">{money(inv.total_amount)}</span>,
    },
    {
      key: 'paid_amount',
      header: 'Paid',
      sortKey: 'paid',
      render: (inv) => <span className="whitespace-nowrap font-semibold tabular-nums text-ink">{money(inv.paid_amount)}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortKey: 'status',
      render: (inv) => (
        <Badge tone={INVOICE_TONE[inv.status] ?? 'neutral'} className={cn('whitespace-nowrap', inv.status === 'cancelled' && 'line-through')}>
          {invoiceStatusLabel(inv.status)}
        </Badge>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      render: (inv) => (
        <div className="flex items-center gap-2 whitespace-nowrap max-md:flex-wrap max-md:whitespace-normal">
          <button
            onClick={() => openPreview(inv, 'invoice')}
            className={cn(SMALL_ACTION, 'border border-line bg-card text-ink-2 hover:bg-canvas')}
          >
            <Eye className="h-3.5 w-3.5" />
            <span>Invoice</span>
          </button>
          {hasReceipt(inv) && (
            <button
              onClick={() => openPreview(inv, 'receipt')}
              className={cn(SMALL_ACTION, 'bg-ok-wash text-ok hover:bg-[#d3eedc]')}
            >
              <Printer className="h-3.5 w-3.5" />
              <span>Receipt</span>
            </button>
          )}
          {canCancelInvoice && inv.status !== 'cancelled' && (
            <button
              onClick={() => {
                const blocked = cancelBlockReason(inv);
                if (blocked) toast.error(`${inv.invoice_number}: ${blocked}.`);
                else setCancelTarget(inv);
              }}
              title={cancelBlockReason(inv) ?? 'Cancel this invoice'}
              aria-label={`Cancel invoice ${inv.invoice_number}`}
              className={cn(SMALL_ACTION, 'text-danger hover:bg-danger-wash', cancelBlockReason(inv) && 'opacity-50')}
            >
              <Ban className="h-3.5 w-3.5" />
              <span>Cancel</span>
            </button>
          )}
        </div>
      ),
    },
  ];

  const paymentColumns: Column<Payment>[] = [
    {
      key: 'id',
      header: 'Reference',
      sortKey: 'receipt_number',
      render: (p) => (
        <span className="whitespace-nowrap font-mono text-xs font-semibold text-ink-2">
          {p.receipt_number || '-'}
        </span>
      ),
    },
    {
      key: 'patient',
      header: 'Patient',
      sortKey: 'patient',
      render: (p) => <PatientCell name={getPatientName(p)} />,
    },
    {
      key: 'amount',
      header: 'Amount',
      sortKey: 'amount',
      render: (p) => <span className="whitespace-nowrap font-semibold tabular-nums text-ink">{money(p.amount)}</span>,
    },
    {
      key: 'payment_method',
      header: 'Method',
      sortKey: 'method',
      render: (p) => (
        <Badge tone="active" className="whitespace-nowrap uppercase">
          {METHOD_LABEL[p.payment_method] ?? p.payment_method}
        </Badge>
      ),
    },
    {
      key: 'payment_date',
      header: 'Date',
      sortKey: 'payment_date',
      render: (p) => <span className="whitespace-nowrap tabular-nums">{formatDayTime(p.payment_date)}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortKey: 'status',
      render: (p) =>
        p.status === 'voided' ? (
          <span title={p.void_reason ?? undefined}>
            <Badge tone="neutral" className="line-through">
              Voided
            </Badge>
          </span>
        ) : (
          <Badge tone="ok">Received</Badge>
        ),
    },
  ];
  if (canVoidPayment) {
    paymentColumns.push({
      key: 'actions',
      header: 'Actions',
      render: (p) =>
        p.status === 'voided' ? (
          <span className="text-xs text-muted">-</span>
        ) : (
          <button
            onClick={() => setVoidTarget(p)}
            aria-label={
              p.receipt_number ? `Void payment ${p.receipt_number}` : `Void payment of ${money(p.amount)} from ${getPatientName(p)}`
            }
            className={cn(SMALL_ACTION, 'text-danger hover:bg-danger-wash')}
          >
            <Undo2 className="h-3.5 w-3.5" />
            <span>Void</span>
          </button>
        ),
    });
  }

  const packageColumns: Column<Package>[] = [
    { key: 'name', header: 'Package', render: (pkg) => (
        <div className="space-y-1">
          <p className="min-w-20 font-semibold text-ink [overflow-wrap:anywhere]">{pkg.name}</p>
          {pkg.status !== 'active' && <Badge tone="neutral">Not offered</Badge>}
        </div>
      ) },
    {
      key: 'total_sessions',
      header: 'Sessions',
      render: (pkg) => (
        <div className="whitespace-nowrap">
          <p>{pkg.total_sessions} sessions</p>
          <p className="text-xs text-muted">valid {pkg.validity_days} days</p>
        </div>
      ),
    },
    { key: 'price', header: 'Price', render: (pkg) => <span className="font-semibold tabular-nums text-ink">{money(pkg.price)}</span> },
  ];
  if (canEditPackage) {
    packageColumns.push({
      key: 'actions',
      header: 'Actions',
      render: (pkg) => (
        <button
          type="button"
          onClick={() => setEditingPackage(pkg)}
          aria-label={`Edit ${pkg.name}`}
          className={cn(SMALL_ACTION, 'border border-line bg-card text-ink-2 hover:bg-canvas')}
        >
          <Pencil className="h-3.5 w-3.5" />
          <span>Edit</span>
        </button>
      ),
    });
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <PageHeader
          title="Billing & Invoices"
          subtitle="Manage patient billing, payments, and packages catalog"
          actions={
            <div className="flex flex-wrap items-center gap-2.5">
              {canRecordPayment && (
                <Button variant="secondary" className="whitespace-nowrap max-sm:gap-1.5 max-sm:px-3" onClick={() => setIsPaymentOpen(true)}>
                  <CreditCard className="h-4 w-4 text-grove" />
                  <span>Record Payment</span>
                </Button>
              )}
              {canCreateInvoice && (
                <Button className="whitespace-nowrap max-sm:gap-1.5 max-sm:px-3" onClick={() => setIsInvoiceOpen(true)}>
                  <Plus className="h-4 w-4" />
                  <span>Create Invoice</span>
                </Button>
              )}
            </div>
          }
        />

        {visibleTabs.length > 0 && (
          <SegmentGroup>
            {visibleTabs.map((tab) => (
              <SegmentTab
                key={tab.key}
                active={activeTab === tab.key}
                onClick={() => setSelectedTab(tab.key)}
                icon={tab.icon}
              >
                {tab.label}
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold tabular-nums text-muted">
                  {counts[tab.key] ?? '–'}
                </span>
              </SegmentTab>
            ))}
          </SegmentGroup>
        )}

        {/* Tab Content */}
        {activeTab === 'invoices' && (
          <div className="space-y-3">
            <ListToolbar active={invList.active} onClear={invList.clear}>
              <SortControl
                options={INVOICE_SORT_OPTIONS}
                sort={invList.state.sort}
                order={invList.state.order}
                onChange={(sort, order) =>
                  invList.update({ sort, order: sort === invList.state.sort ? order : orderForSort(INVOICE_LIST, sort) })
                }
              />
              <FilterSelect
                label="Status"
                // An old link may still say "issued"; it is the same choice now.
                value={invList.state.filters.status === 'issued' ? 'unpaid' : invList.state.filters.status ?? ''}
                options={INVOICE_STATUS_OPTIONS}
                allLabel="All statuses"
                onChange={(v) => invList.update({ filters: { status: v } })}
              />
              <DateRangeFilter
                label="Issued"
                from={invList.state.filters.start_date ?? ''}
                to={invList.state.filters.end_date ?? ''}
                onChange={(r) => invList.update({ filters: { start_date: r.from, end_date: r.to } })}
              />
            </ListToolbar>
            {loadFailed(invoicesQuery) ? (
              <LoadError things="invoices" onRetry={invoicesQuery.refetch} />
            ) : (
            <DataTable
              columns={invoiceColumns}
              data={invoices}
              isLoading={isLoadingInvoices}
              searchPlaceholder="Number or patient"
              searchValue={invList.state.q}
              onSearchChange={(q) => invList.update({ q })}
              sort={{ key: invList.state.sort, order: invList.state.order }}
              onSortChange={(key) =>
                invList.update(
                  key === invList.state.sort
                    ? { order: invList.state.order === 'asc' ? 'desc' : 'asc' }
                    : { sort: key, order: orderForSort(INVOICE_LIST, key) },
                )
              }
              totalItems={invoicesQuery.data?.total ?? 0}
              currentPage={invList.state.page}
              pageSize={invList.state.size}
              onPageChange={(page) => invList.update({ page })}
              onPageSizeChange={(size) => invList.update({ size })}
            />
            )}
          </div>
        )}

        {activeTab === 'payments' && (
          <div className="space-y-3">
            <ListToolbar active={payList.active} onClear={payList.clear}>
              <SortControl
                options={PAYMENT_SORT_OPTIONS}
                sort={payList.state.sort}
                order={payList.state.order}
                onChange={(sort, order) =>
                  payList.update({ sort, order: sort === payList.state.sort ? order : orderForSort(PAYMENT_LIST, sort) })
                }
              />
              <FilterSelect
                label="Method"
                value={payList.state.filters.method ?? ''}
                options={PAYMENT_METHOD_OPTIONS}
                allLabel="All methods"
                onChange={(v) => payList.update({ filters: { method: v } })}
              />
              <FilterSelect
                label="Status"
                value={payList.state.filters.status ?? ''}
                options={PAYMENT_STATUS_OPTIONS}
                allLabel="All statuses"
                onChange={(v) => payList.update({ filters: { status: v } })}
              />
              <DateRangeFilter
                label="Paid"
                from={payList.state.filters.start_date ?? ''}
                to={payList.state.filters.end_date ?? ''}
                onChange={(r) => payList.update({ filters: { start_date: r.from, end_date: r.to } })}
              />
            </ListToolbar>
            {loadFailed(paymentsQuery) ? (
              <LoadError things="payments" onRetry={paymentsQuery.refetch} />
            ) : (
            <DataTable
              columns={paymentColumns}
              data={payments}
              isLoading={isLoadingPayments}
              searchPlaceholder="Receipt or patient"
              searchValue={payList.state.q}
              onSearchChange={(q) => payList.update({ q })}
              sort={{ key: payList.state.sort, order: payList.state.order }}
              onSortChange={(key) =>
                payList.update(
                  key === payList.state.sort
                    ? { order: payList.state.order === 'asc' ? 'desc' : 'asc' }
                    : { sort: key, order: orderForSort(PAYMENT_LIST, key) },
                )
              }
              totalItems={paymentsQuery.data?.total ?? 0}
              currentPage={payList.state.page}
              pageSize={payList.state.size}
              onPageChange={(page) => payList.update({ page })}
              onPageSizeChange={(size) => payList.update({ size })}
            />
            )}
          </div>
        )}

        {activeTab === 'packages' && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="max-w-xl text-sm text-muted">
                Treatment packages of your clinic. They show up under &quot;Add package&quot; when you create an invoice.
              </p>
              {canAddPackage && (
                <Button onClick={() => setEditingPackage('new')}>
                  <Plus className="h-4 w-4" />
                  <span>Add Package</span>
                </Button>
              )}
            </div>
            {loadFailed(packagesQuery) ? (
              <LoadError things="packages" onRetry={packagesQuery.refetch} />
            ) : (
              <DataTable
                columns={packageColumns}
                data={packages}
                isLoading={packagesQuery.isLoading}
                searchField={(pkg) => pkg.name}
                searchPlaceholder="Search packages"
                emptyMessage="No packages here yet."
              />
            )}
          </div>
        )}

        {/* Drawers & Printable Preview Modal */}
        <CreateInvoiceSlideOver isOpen={isInvoiceOpen} onClose={() => setIsInvoiceOpen(false)} />
        <RecordPaymentSlideOver isOpen={isPaymentOpen} onClose={() => setIsPaymentOpen(false)} />
        <PackageSlideOver
          item={editingPackage === 'new' ? null : editingPackage}
          isOpen={editingPackage !== null}
          onClose={() => setEditingPackage(null)}
        />
        <ReasonSlideOver
          isOpen={!!cancelTarget}
          onClose={() => setCancelTarget(null)}
          title="Cancel Invoice"
          subtitle={cancelTarget?.invoice_number}
          summary={
            cancelTarget && (
              <>
                Invoice <strong>{cancelTarget.invoice_number}</strong> for <strong>{getPatientName(cancelTarget)}</strong> (
                {money(cancelTarget.total_amount)}) will be marked cancelled. It stays in the list and cannot be reopened or moved back to
                draft.
              </>
            )
          }
          confirmLabel="Cancel Invoice"
          isPending={cancelInvoice.isPending}
          onConfirm={async (reason) => {
            if (!cancelTarget) return;
            try {
              await cancelInvoice.mutateAsync({ invoiceId: cancelTarget.id, reason });
              toast.success(`Invoice ${cancelTarget.invoice_number} cancelled`);
              setCancelTarget(null);
            } catch (err: any) {
              toast.error(err?.message || 'Could not cancel the invoice');
            }
          }}
        />
        <ReasonSlideOver
          isOpen={!!voidTarget}
          onClose={() => setVoidTarget(null)}
          title="Void Payment"
          subtitle={voidTarget?.receipt_number ? `Receipt ${voidTarget.receipt_number}` : undefined}
          summary={
            voidTarget && (
              <>
                The payment of <strong>{money(voidTarget.amount)}</strong> from <strong>{getPatientName(voidTarget)}</strong> will be
                voided. The invoice balance goes up by the same amount. The row stays in the log, marked voided.
              </>
            )
          }
          confirmLabel="Void Payment"
          minLength={VOID_REASON_MIN}
          isPending={voidPayment.isPending}
          onConfirm={async (reason) => {
            if (!voidTarget) return;
            try {
              await voidPayment.mutateAsync({ paymentId: voidTarget.id, reason });
              toast.success('Payment voided');
              setVoidTarget(null);
            } catch (err: any) {
              toast.error(err?.message || 'Could not void the payment');
            }
          }}
        />
        <InvoicePreviewModal
          isOpen={!!previewInvoice}
          onClose={closePreview}
          invoice={previewInvoice}
          mode={previewMode}
        />
      </div>
    </AppShell>
  );
}
