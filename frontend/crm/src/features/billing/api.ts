import { useQuery, useMutation, useQueryClient, keepPreviousData, type QueryClient } from '@tanstack/react-query';
import { apiClient } from '../../lib/api-client';
import { fetchAllPages, fetchPage, Page } from '../../lib/paged';
import { documentFileName, filenameFromDisposition } from '../../lib/download-name';
import { Invoice, Payment, Package } from '../../types/api';
import { InvoiceFormValues, PaymentFormValues } from '../../lib/schemas';

export const BILLING_QUERY_KEY = ['billing'];

/** 409: the invoice or payment is no longer what this screen shows (cancelled, voided). Read it again. */
function refreshAfterConflict(queryClient: QueryClient, error: unknown) {
  if ((error as { response?: { status?: number } } | null)?.response?.status === 409) {
    queryClient.invalidateQueries({ queryKey: BILLING_QUERY_KEY });
  }
}

/** What a paged list screen asks for: page, search, allowlisted sort and the server-side filters. */
export interface PageQuery {
  page: number;
  pageSize: number;
  search?: string;
  sort?: string;
  order?: 'asc' | 'desc';
  /** status, method, start_date, end_date ... as the API names them. */
  filters?: Record<string, string | undefined>;
}

function listParams({ search, sort, order, filters }: PageQuery) {
  return { search: search?.trim(), sort, order, ...(filters ?? {}) };
}

/** One page of invoices (newest first unless sorted) with the server's total. */
export function useInvoicesPage(query: PageQuery, enabled = true) {
  return useQuery<Page<Invoice>>({
    queryKey: [...BILLING_QUERY_KEY, 'invoices', 'page', listParams(query), query.page, query.pageSize],
    queryFn: () => fetchPage<Invoice>('/invoices', listParams(query), (query.page - 1) * query.pageSize, query.pageSize),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** One page of payments (newest first unless sorted) with the server's total. */
export function usePaymentsPage(query: PageQuery, enabled = true) {
  return useQuery<Page<Payment>>({
    queryKey: [...BILLING_QUERY_KEY, 'payments', 'page', listParams(query), query.page, query.pageSize],
    queryFn: () => fetchPage<Payment>('/payments', listParams(query), (query.page - 1) * query.pageSize, query.pageSize),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** How many invoices / payments exist (no search), for the tab badges. */
export function useBillingTotal(kind: 'invoices' | 'payments', enabled = true) {
  return useQuery<number>({
    queryKey: [...BILLING_QUERY_KEY, kind, 'total'],
    queryFn: async () => (await fetchPage<unknown>(`/${kind}`, {}, 0, 1)).total,
    enabled,
  });
}

/** Every invoice (all pages), or one patient's. For pickers and the patient tab, not for tables. */
export function useInvoices(enabled = true, opts: { patientId?: string } = {}) {
  return useQuery<Invoice[]>({
    queryKey: [...BILLING_QUERY_KEY, 'invoices', 'all', { patientId: opts.patientId ?? null }],
    queryFn: () => fetchAllPages<Invoice>('/invoices', { patient_id: opts.patientId }),
    enabled,
  });
}

/** Payments recorded against one invoice (for the receipt). */
export function useInvoicePayments(invoiceId: string | null | undefined, enabled = true) {
  return useQuery<Payment[]>({
    queryKey: [...BILLING_QUERY_KEY, 'payments', 'invoice', invoiceId],
    queryFn: async () => {
      const res = await apiClient.get('/payments', { params: { invoice_id: invoiceId, limit: 500 } });
      const raw = res.data?.items ?? res.data?.data ?? res.data;
      if (Array.isArray(raw)) return raw;
      if (raw && Array.isArray(raw.items)) return raw.items;
      return [];
    },
    enabled: enabled && !!invoiceId,
  });
}

export function usePackages(enabled = true) {
  return useQuery<Package[]>({
    queryKey: [...BILLING_QUERY_KEY, 'packages'],
    queryFn: () => fetchAllPages<Package>('/packages'),
    enabled,
  });
}

export interface PackageInput {
  name: string;
  total_sessions: number;
  /** Decimal string, e.g. "5000.00". */
  price: string;
  validity_days: number;
  status?: 'active' | 'inactive';
}

/** Add a package, or change only the given fields of one (with the version the form was opened with). */
export function useSavePackage() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, values }: { id?: string; values: Partial<PackageInput> & { expected_updated_at?: string } }) => {
      const res = id ? await apiClient.patch(`/packages/${id}`, values) : await apiClient.post('/packages', values);
      return res.data as Package;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [...BILLING_QUERY_KEY, 'packages'] }),
  });
}

/** Form values plus the optional percent fields (D-026); an amount is left out when its percent is sent. */
export type InvoiceCreatePayload = Omit<InvoiceFormValues, 'discount_amount' | 'tax_amount'> & {
  discount_amount?: number;
  tax_amount?: number;
  discount_percent?: string;
  tax_percent?: string;
  /** Required by the server when the discount is above 20% (PR B). */
  discount_reason?: string;
};

export function useCreateInvoice() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: InvoiceCreatePayload) => {
      const res = await apiClient.post('/invoices', values);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: BILLING_QUERY_KEY });
    },
  });
}

export function useRecordPayment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: PaymentFormValues) => {
      const res = await apiClient.post(`/invoices/${values.invoice_id}/payments`, values);
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: BILLING_QUERY_KEY });
    },
    onError: (error) => refreshAfterConflict(queryClient, error),
  });
}

export type InvoicePdfKind = 'invoice' | 'receipt';

/**
 * N2: the name the server sends, "Priya Sharma (INV-2627-000012).pdf" for an
 * invoice and "Priya Sharma (RCP-2627-000031).pdf" for a receipt. Used only
 * when the browser does not show the Content-Disposition header.
 */
export function invoicePdfFilename(patientName: string, documentNumber: string): string {
  return documentFileName(patientName, documentNumber);
}

/**
 * Fetch the server-rendered PDF (GET /invoices/{id}/pdf/download) and save it.
 * N2: the saved name is the server's Content-Disposition (CORS exposes it
 * since 30 Nov 2026); if it cannot be read the same name is built here.
 * Returns the name the file was saved under.
 */
export async function downloadInvoicePdf(
  invoiceId: string,
  patientName: string,
  documentNumber: string,
  kind: InvoicePdfKind,
  /** D-043: the payment a receipt is for; without it the latest completed payment. */
  paymentId?: string,
): Promise<string> {
  const params = kind === 'receipt' ? { kind, ...(paymentId ? { payment_id: paymentId } : {}) } : undefined;
  const res = await apiClient.get(`/invoices/${invoiceId}/pdf/download`, {
    params,
    responseType: 'blob',
  });
  const blob = res.data instanceof Blob ? res.data : new Blob([res.data], { type: 'application/pdf' });
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  const filename =
    filenameFromDisposition(res.headers?.['content-disposition']) ?? invoicePdfFilename(patientName, documentNumber);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
  return filename;
}

/** Void a payment (POST /payments/{id}/void). Reason: at least 5 characters (PR #69). */
export function useVoidPayment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ paymentId, reason }: { paymentId: string; reason: string }) => {
      const res = await apiClient.post(`/payments/${paymentId}/void`, { reason });
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: BILLING_QUERY_KEY });
    },
    onError: (error) => refreshAfterConflict(queryClient, error),
  });
}

/**
 * Cancel an invoice (PATCH status=cancelled + cancel_reason). The server never
 * moves an issued invoice back to draft, and a cancelled one stays cancelled.
 */
export function useCancelInvoice() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ invoiceId, reason }: { invoiceId: string; reason: string }) => {
      const res = await apiClient.patch(`/invoices/${invoiceId}`, { status: 'cancelled', cancel_reason: reason });
      return res.data?.data || res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: BILLING_QUERY_KEY });
    },
    onError: (error) => refreshAfterConflict(queryClient, error),
  });
}

export const VOID_REASON_MIN = 5;

/** Invoice can be cancelled from the UI: not already cancelled, and no live payments on it. */
export function cancelBlockReason(inv: { status: string; paid_amount: number | string }): string | null {
  if (inv.status === 'cancelled') return 'Already cancelled';
  if (Number(inv.paid_amount || 0) > 0) return 'Void the payments on this invoice first';
  return null;
}
