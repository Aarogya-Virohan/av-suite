import type {
  ClinicTwoStep,
  SetTwoStepModeRequest,
  TwoStepMode,
  TwoStepResetResult,
  AuditLog,
  AuditLogParams,
  ChangePasswordRequest,
  ClinicCodeChangeRequest,
  ClinicCreate,
  ClinicOnboardRequest,
  ClinicOnboardResponse,
  OwnerTitleChangeRequest,
  OwnerTitleResult,
  TempPasswordResult,
  ClinicDetail,
  ClinicListItem,
  Entitlement,
  EntitlementUpdate,
  ItemResponse,
  LoginChallenge,
  LoginRequest,
  MfaRequest,
  Operator,
  OperatorCreate,
  OperatorUpdate,
  Organization,
  OrganizationCreate,
  OrganizationDetail,
  OrganizationListItem,
  OrganizationListParams,
  OrganizationMergeRequest,
  OrganizationUpdate,
  Overview,
  PageResponse,
  PaginationParams,
  PlatformTokenResponse,
  ProductCatalogItem,
  StatusChangeRequest,
  UsageParams,
  UsageRow,
  ContentPost,
  ContentPostFields,
  ContentPostUpdate,
  ImageUpload,
  NewsletterCount,
  StoreBrand,
  StoreBrandFields,
  StoreCategory,
  StoreCategoryFields,
  StoreProduct,
  StoreProductFields,
  StoreProductUpdate,
  StoreSiteItem,
  StoreSiteItemFields,
  StoreSiteItemUpdate,
  StoreTool,
  StoreToolUpdate,
  DecideRefundRequest,
  Payment,
  PaymentDetail,
  PaymentListParams,
  RefundRequest,
  RefundResult,
  RefundState,
  StopAutoDebitResult,
} from './types';

/** Marketplace: platform.store.read / manage (docs/marketplace/API_CONTRACT.md). */
export interface StoreApi {
  listStoreTools(): Promise<ItemResponse<StoreTool[]>>;
  updateStoreTool(id: string, body: StoreToolUpdate): Promise<ItemResponse<StoreTool>>;
  listStoreCategories(): Promise<ItemResponse<StoreCategory[]>>;
  createStoreCategory(body: StoreCategoryFields): Promise<ItemResponse<StoreCategory>>;
  updateStoreCategory(id: string, body: Partial<StoreCategoryFields>): Promise<ItemResponse<StoreCategory>>;
  listStoreBrands(): Promise<ItemResponse<StoreBrand[]>>;
  createStoreBrand(body: StoreBrandFields): Promise<ItemResponse<StoreBrand>>;
  updateStoreBrand(id: string, body: Partial<StoreBrandFields>): Promise<ItemResponse<StoreBrand>>;
  listStoreProducts(params: PaginationParams): Promise<PageResponse<StoreProduct>>;
  createStoreProduct(body: StoreProductFields): Promise<ItemResponse<StoreProduct>>;
  updateStoreProduct(id: string, body: StoreProductUpdate): Promise<ItemResponse<StoreProduct>>;
  listPosts(params: PaginationParams): Promise<PageResponse<ContentPost>>;
  createPost(body: ContentPostFields): Promise<ItemResponse<ContentPost>>;
  getPost(id: string): Promise<ItemResponse<ContentPost>>;
  updatePost(id: string, body: ContentPostUpdate): Promise<ItemResponse<ContentPost>>;
  /** Refused by the server while the post is published. */
  deletePost(id: string): Promise<unknown>;
  listSiteItems(): Promise<ItemResponse<StoreSiteItem[]>>;
  createSiteItem(body: StoreSiteItemFields): Promise<ItemResponse<StoreSiteItem>>;
  updateSiteItem(id: string, body: StoreSiteItemUpdate): Promise<ItemResponse<StoreSiteItem>>;
  deleteSiteItem(id: string): Promise<unknown>;
  /** Multipart, field "file". onProgress gets 0 to 100. */
  uploadStoreImage(file: File, onProgress?: (percent: number) => void): Promise<ItemResponse<ImageUpload>>;
  getNewsletterCount(): Promise<ItemResponse<NewsletterCount>>;
}

/** Payments: platform.payments.read / manage (docs/marketplace/PAYMENTS_ADMIN.md). */
export interface PaymentsApi {
  listPayments(params: PaymentListParams): Promise<PageResponse<Payment>>;
  getPayment(id: string): Promise<ItemResponse<PaymentDetail>>;
  refundPayment(id: string, body: RefundRequest): Promise<ItemResponse<RefundResult>>;
  /** Ask Razorpay now about a refund that waits. */
  checkWaitingRefund(id: string, refundId: string): Promise<ItemResponse<RefundState>>;
  /** For a refund with needs_decision. */
  decideRefund(id: string, refundId: string, body: DecideRefundRequest): Promise<ItemResponse<RefundState>>;
  /** Again, after a refund whose stop did not work. */
  stopAutoDebit(id: string, body: StatusChangeRequest): Promise<ItemResponse<StopAutoDebitResult>>;
}

/**
 * One method per route of section 11 (all under /api/v1/platform/).
 * Every adapter (mock, http) implements this interface. Failures throw
 * PlatformApiError; successes return the backend envelope unchanged.
 */
export interface PlatformApi extends StoreApi, PaymentsApi {
  // auth (public)
  login(body: LoginRequest): Promise<ItemResponse<LoginChallenge>>;
  verifyMfa(body: MfaRequest): Promise<ItemResponse<PlatformTokenResponse>>;

  /**
   * Signed-in operator changes their own password. Works for any operator, also
   * while the first change is still pending. The answer carries a new token;
   * the old one (and every other session of this operator) stops working.
   */
  changePassword(body: ChangePasswordRequest): Promise<ItemResponse<PlatformTokenResponse>>;

  // platform.usage.read
  getOverview(): Promise<ItemResponse<Overview>>;
  getUsage(params: UsageParams): Promise<PageResponse<UsageRow>>;

  // any operator. confirm in S3 (not in section 11)
  listProducts(): Promise<ItemResponse<ProductCatalogItem[]>>;

  // platform.organizations.read / manage
  listOrganizations(params: OrganizationListParams): Promise<PageResponse<OrganizationListItem>>;
  createOrganization(body: OrganizationCreate): Promise<ItemResponse<Organization>>;
  getOrganization(id: string): Promise<ItemResponse<OrganizationDetail>>;
  updateOrganization(id: string, body: OrganizationUpdate): Promise<ItemResponse<Organization>>;
  suspendOrganization(id: string, body: StatusChangeRequest): Promise<ItemResponse<Organization>>;
  activateOrganization(id: string, body: StatusChangeRequest): Promise<ItemResponse<Organization>>;
  createClinic(organizationId: string, body: ClinicCreate): Promise<ItemResponse<ClinicListItem>>;
  mergeOrganization(id: string, body: OrganizationMergeRequest): Promise<ItemResponse<OrganizationDetail>>;

  getClinic(id: string): Promise<ItemResponse<ClinicDetail>>;
  /** D-046: clinic + owner in one transaction. The temp password is in this answer only. */
  onboardClinic(body: ClinicOnboardRequest): Promise<ItemResponse<ClinicOnboardResponse>>;
  /** Owner reset (D-045). New temp password, shown once. */
  resetOwnerPassword(clinicId: string): Promise<ItemResponse<TempPasswordResult>>;
  /** AUTH-b: staff of the clinic with their two-step state (no patients). */
  getClinicTwoStep(clinicId: string): Promise<ItemResponse<ClinicTwoStep>>;
  /** AUTH-b: switch two-step sign-in off for a lost phone. Reason required. */
  resetUserTwoStep(clinicId: string, userId: string, body: StatusChangeRequest): Promise<ItemResponse<TwoStepResetResult>>;
  /** AUTH-b round 2: Reminder ("optional") or Required ("everyone"). Reason required. */
  setClinicTwoStepMode(clinicId: string, body: SetTwoStepModeRequest): Promise<ItemResponse<{ clinic_policy: string; mode: TwoStepMode }>>;
  /** Set or clear the owner's title. Needs no reason. */
  setOwnerTitle(clinicId: string, body: OwnerTitleChangeRequest): Promise<ItemResponse<OwnerTitleResult>>;
  /** D-047: refused (409) once the clinic has any document. */
  changeClinicCode(clinicId: string, body: ClinicCodeChangeRequest): Promise<ItemResponse<ClinicListItem>>;
  suspendClinic(id: string, body: StatusChangeRequest): Promise<ItemResponse<ClinicListItem>>;
  activateClinic(id: string, body: StatusChangeRequest): Promise<ItemResponse<ClinicListItem>>;

  // platform.entitlements.manage
  setClinicProduct(clinicId: string, productKey: string, body: EntitlementUpdate): Promise<ItemResponse<Entitlement>>;

  // platform.audit.read
  listAuditLogs(params: AuditLogParams): Promise<PageResponse<AuditLog>>;

  // platform.operators.manage
  listOperators(params: PaginationParams): Promise<PageResponse<Operator>>;
  /** decision: S2 (CLI-only today). Not used by the UI. */
  createOperator(body: OperatorCreate): Promise<ItemResponse<Operator>>;
  /**
   * Console may only take access away: deactivate any operator (not yourself,
   * not the last active Owner) and reactivate Support. Role changes and Owner
   * reactivation are CLI only (403).
   */
  updateOperator(id: string, body: OperatorUpdate): Promise<ItemResponse<Operator>>;
}

/** Supplies the current platform access token to an adapter. */
export type TokenProvider = () => string | null;
