import axios, { AxiosError, type AxiosInstance } from 'axios';
import type { PlatformApi, TokenProvider } from './api';
import { PLATFORM_ERROR_CODES, PlatformApiError } from './errors';
import { toPlatformApiError } from './http-errors';

/** A 10 MB picture on a slow line needs longer than the 20 s of a normal call. */
const UPLOAD_TIMEOUT_MS = 180_000;
/** The server asks Razorpay several times before it answers. */
const REFUND_TIMEOUT_MS = 120_000;

/** Public routes: a 401 here is a wrong password or code, not an expired session. */
const PUBLIC_PATHS = ['/auth/login', '/auth/mfa'];

function isPublicPath(url: string | undefined): boolean {
  return !!url && PUBLIC_PATHS.some((path) => url.startsWith(path));
}

/**
 * Real adapter for /api/v1/platform/ (U6). Same PlatformApi as the mock, so
 * screens do not know which one they talk to.
 *
 * `baseUrl` null = the deploy has no NEXT_PUBLIC_API_URL: every call fails
 * with a clear message instead of guessing a host.
 */
export function createHttpPlatformApi(
  baseUrl: string | null,
  getToken: TokenProvider,
  onUnauthorized: () => void,
  onPasswordChangeRequired: () => void = () => {},
): PlatformApi {
  const client: AxiosInstance = axios.create({
    baseURL: baseUrl ? `${baseUrl.replace(/\/+$/, '')}/api/v1/platform` : undefined,
    headers: { 'Content-Type': 'application/json' },
    timeout: 20_000,
  });

  client.interceptors.request.use((config) => {
    if (!baseUrl) {
      return Promise.reject(
        new PlatformApiError(0, { code: 'CONFIG_ERROR', message: 'The Control Center is not connected to the platform API. Tell the AV tech team.' }),
      );
    }
    const token = getToken();
    if (token) config.headers.Authorization = `Bearer ${token}`;
    return config;
  });

  client.interceptors.response.use(
    (response) => {
      // A proxy or a wrong URL can answer 200 with HTML. Anything but the envelope is a failure.
      const body = response.data as unknown;
      // The temp-password routes may answer the bare object of the D-045 contract; it is
      // wrapped below. Rejecting it here would lose a password that is shown only once.
      if (!body || typeof body !== 'object' || !('data' in body || 'temp_password' in body)) {
        return Promise.reject(new PlatformApiError(502, { code: 'BAD_RESPONSE', message: 'The server sent an unexpected answer. Try again.' }));
      }
      return response;
    },
    (error: unknown) => {
      if (error instanceof PlatformApiError) return Promise.reject(error);
      const axiosError = error as AxiosError;
      const status = axiosError.response?.status ?? 0;
      if (status === 401 && !isPublicPath(axiosError.config?.url)) onUnauthorized();
      const apiError = toPlatformApiError(status, axiosError.response?.data);
      // The account still has to choose its own password: the console takes over and shows that screen.
      if (status === 403 && apiError.code === PLATFORM_ERROR_CODES.PASSWORD_CHANGE_REQUIRED) onPasswordChangeRequired();
      return Promise.reject(apiError);
    },
  );

  const get = async <T>(url: string, params?: object) => (await client.get<T>(url, { params: cleanParams(params) })).data;
  const post = async <T>(url: string, body?: unknown, timeout?: number) => (await client.post<T>(url, body, timeout ? { timeout } : undefined)).data;
  const patch = async <T>(url: string, body: unknown) => (await client.patch<T>(url, body)).data;
  const put = async <T>(url: string, body: unknown) => (await client.put<T>(url, body)).data;
  const del = async (url: string) => (await client.delete<unknown>(url)).data;
  const id = encodeURIComponent;
  /** Envelope {data, meta} or the bare object of the contract, always returned as an envelope. */
  const asItem = <T>(body: unknown): T => (body && typeof body === 'object' && 'data' in body ? body : { data: body, meta: null }) as T;

  return {
    login: (body) => post('/auth/login', body),
    verifyMfa: (body) => post('/auth/mfa', body),
    changePassword: (body) => post('/auth/change-password', body),
    getOverview: () => get('/overview'),
    getUsage: (params) => get('/usage', params),
    listProducts: () => get('/products'),
    listOrganizations: (params) => get('/organizations', params),
    createOrganization: (body) => post('/organizations', body),
    getOrganization: (orgId) => get(`/organizations/${id(orgId)}`),
    updateOrganization: (orgId, body) => patch(`/organizations/${id(orgId)}`, body),
    suspendOrganization: (orgId, body) => post(`/organizations/${id(orgId)}/suspend`, body),
    activateOrganization: (orgId, body) => post(`/organizations/${id(orgId)}/activate`, body),
    createClinic: (orgId, body) => post(`/organizations/${id(orgId)}/clinics`, body),
    mergeOrganization: (orgId, body) => post(`/organizations/${id(orgId)}/merge`, body),
    getClinic: (clinicId) => get(`/clinics/${id(clinicId)}`),
    onboardClinic: async (body) => asItem(await post<unknown>('/clinics', body)),
    resetOwnerPassword: async (clinicId) => asItem(await post<unknown>(`/clinics/${id(clinicId)}/owner/reset-password`)),
    getClinicTwoStep: (clinicId) => get(`/clinics/${id(clinicId)}/two-step`),
    setClinicTwoStepMode: (clinicId, body) => put(`/clinics/${id(clinicId)}/two-step`, body),
    resetUserTwoStep: (clinicId, userId, body) => post(`/clinics/${id(clinicId)}/users/${id(userId)}/two-step/reset`, body),
    setOwnerTitle: (clinicId, body) => patch(`/clinics/${id(clinicId)}/owner`, body),
    changeClinicCode: (clinicId, body) => patch(`/clinics/${id(clinicId)}/code`, body),
    suspendClinic: (clinicId, body) => post(`/clinics/${id(clinicId)}/suspend`, body),
    activateClinic: (clinicId, body) => post(`/clinics/${id(clinicId)}/activate`, body),
    setClinicProduct: (clinicId, productKey, body) => put(`/clinics/${id(clinicId)}/products/${id(productKey)}`, body),
    listAuditLogs: (params) => get('/audit-logs', params),
    listOperators: (params) => get('/operators', params),
    // No POST /operators route exists (S2 rule: operators are created from the CLI only).
    createOperator: () =>
      Promise.reject(
        new PlatformApiError(403, {
          code: PLATFORM_ERROR_CODES.FORBIDDEN,
          message: 'Operators are created from the command line only.',
        }),
      ),
    updateOperator: (opId, body) => patch(`/operators/${id(opId)}`, body),

    listStoreTools: () => get('/store/tools'),
    updateStoreTool: (toolId, body) => patch(`/store/tools/${id(toolId)}`, body),
    listStoreCategories: () => get('/store/categories'),
    createStoreCategory: (body) => post('/store/categories', body),
    updateStoreCategory: (categoryId, body) => patch(`/store/categories/${id(categoryId)}`, body),
    listStoreBrands: () => get('/store/brands'),
    createStoreBrand: (body) => post('/store/brands', body),
    updateStoreBrand: (brandId, body) => patch(`/store/brands/${id(brandId)}`, body),
    listStoreProducts: (params) => get('/store/products', params),
    createStoreProduct: (body) => post('/store/products', body),
    updateStoreProduct: (productId, body) => patch(`/store/products/${id(productId)}`, body),
    listPosts: (params) => get('/store/posts', params),
    createPost: (body) => post('/store/posts', body),
    getPost: (postId) => get(`/store/posts/${id(postId)}`),
    updatePost: (postId, body) => patch(`/store/posts/${id(postId)}`, body),
    deletePost: (postId) => del(`/store/posts/${id(postId)}`),
    listSiteItems: () => get('/store/site-items'),
    createSiteItem: (body) => post('/store/site-items', body),
    updateSiteItem: (itemId, body) => patch(`/store/site-items/${id(itemId)}`, body),
    deleteSiteItem: (itemId) => del(`/store/site-items/${id(itemId)}`),
    uploadStoreImage: async (file, onProgress) => {
      const form = new FormData();
      form.append('file', file);
      const response = await client.post('/store/images', form, {
        // Without its own type the JSON default applies and axios turns the form into JSON.
        // The browser adds the boundary.
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: UPLOAD_TIMEOUT_MS,
        onUploadProgress: (event) => {
          if (event.total) onProgress?.(Math.min(100, Math.round((event.loaded / event.total) * 100)));
        },
      });
      return response.data;
    },
    getNewsletterCount: () => get('/store/newsletter'),

    listPayments: (params) => get('/payments', params),
    getPayment: (paymentId) => get(`/payments/${id(paymentId)}`),
    refundPayment: (paymentId, body) => post(`/payments/${id(paymentId)}/refund`, body, REFUND_TIMEOUT_MS),
    checkWaitingRefund: (paymentId, refundId) => post(`/payments/${id(paymentId)}/refunds/${id(refundId)}/check`, undefined, REFUND_TIMEOUT_MS),
    decideRefund: (paymentId, refundId, body) => post(`/payments/${id(paymentId)}/refunds/${id(refundId)}/decide`, body, REFUND_TIMEOUT_MS),
    stopAutoDebit: (paymentId, body) => post(`/payments/${id(paymentId)}/stop-auto-debit`, body, REFUND_TIMEOUT_MS),
  };
}

/** Drop undefined / empty values so they never reach the query string. */
function cleanParams(params: object | undefined): object | undefined {
  if (!params) return undefined;
  return Object.fromEntries(Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== ''));
}
