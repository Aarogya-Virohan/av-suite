import { Exercise, ExercisePhoto, GenderImages, Patient, PatientGender, PhotoAngle, RxMode, SavedPrescription, Side } from "@/types/exercise";
import { BASE_PATH, redirectToHubLogin, rememberPageOwner } from "@/lib/hub";
import { IDEMPOTENCY_HEADER, answerLeavesOpen, joinSame, startSave } from "./api-errors-once";
import { handlePasswordChangeRequired, permissionSafeMessage } from "./api-errors";
import { SUSPENDED_CODE, reportSuspended } from "@/lib/suspended";
import { filenameFromDisposition } from "@/lib/download-name";
import { searchTerm, type PatientPage } from "@/lib/patient-search";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const API = `${BASE_URL}/api/v1`;

const TOKEN_KEY = "token";
const EMAIL_KEY = "userEmail";

// --------------------------------------------------------------- session

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setSession(token: string, email: string) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(EMAIL_KEY, email);
}

export function clearSession() {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(EMAIL_KEY);
  } catch {
    // storage blocked: nothing to clear
  }
}

// --------------------------------------------------------------- errors

export interface WorkspaceOption {
  clinic_id: string;
  name: string;
  role?: string;
}

/**
 * Error from the API with the backend's message, never "[object Object]".
 * The backend sends either detail: "text" (FastAPI HTTPException),
 * detail: {code, message, ...} (structured errors such as
 * WORKSPACE_SELECTION_REQUIRED), detail: [...] (validation) or
 * meta.error.message (the envelope).
 */
export class ApiError extends Error {
  status: number;
  code?: string;
  workspaces?: WorkspaceOption[];

  constructor(message: string, status: number, code?: string, workspaces?: WorkspaceOption[]) {
    super(message);
    this.status = status;
    this.code = code;
    this.workspaces = workspaces;
  }
}

function friendlyStatus(status: number): string {
  if (status === 401) return "Your session has ended. Please sign in again.";
  if (status === 403) return "You do not have access to this.";
  if (status === 404) return "Not found.";
  if (status >= 500) return "The server ran into a problem. Please try again.";
  return "Something went wrong. Please try again.";
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // not JSON
  }
  const b = body as {
    detail?: unknown;
    message?: unknown;
    meta?: { error?: { message?: unknown; code?: unknown; details?: unknown } };
  } | null;
  const detail = b?.detail;

  let message: string | undefined;
  let code: string | undefined;
  let workspaces: WorkspaceOption[] | undefined;

  if (typeof detail === "string") {
    message = detail;
  } else if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: unknown } | undefined;
    if (typeof first?.msg === "string") message = first.msg.replace(/^Value error, /, "");
  } else if (detail && typeof detail === "object") {
    const d = detail as { message?: unknown; code?: unknown; workspaces?: unknown };
    if (typeof d.message === "string") message = d.message;
    if (typeof d.code === "string") code = d.code;
    if (Array.isArray(d.workspaces)) {
      workspaces = d.workspaces.filter(
        (w): w is WorkspaceOption =>
          !!w &&
          typeof (w as WorkspaceOption).clinic_id === "string" &&
          typeof (w as WorkspaceOption).name === "string"
      );
    }
  }
  if (!message && typeof b?.meta?.error?.message === "string") message = b.meta.error.message;
  if (!code && typeof b?.meta?.error?.code === "string") code = b.meta.error.code;
  if (!message && typeof b?.message === "string") message = b.message;

  // U4: clinic or organization paused: clear the session, full-page screen.

  if (response.status === 403 && code === SUSPENDED_CODE) reportSuspended(b?.meta?.error?.details);


  // A raw capability key never reaches the screen.
  message = permissionSafeMessage(response.status, message, code);
  // Temporary password: the CRM holds the change-password screen.
  handlePasswordChangeRequired(response.status, code);

  return new ApiError(message || friendlyStatus(response.status), response.status, code, workspaces);
}

function networkError(): ApiError {
  return new ApiError(
    "Could not reach the server. Check your internet connection and try again.",
    0,
    "NETWORK"
  );
}

// --------------------------------------------------------------- request

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  // FormData sets its own multipart Content-Type with the boundary.
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
    rememberPageOwner(token);
  }

  // BT-B5, BT-B6: a double click is sent once, a repeated save carries the key of the first one.
  const method = init.method ?? "GET";
  const text = init.body === undefined || init.body === null ? "" : typeof init.body === "string" ? init.body : null;
  let response: Response;
  try {
    const answer = await joinSame(method, path, text, token, async () => {
      const save = startSave(method, path, text, token);
      if (save) headers.set(IDEMPOTENCY_HEADER, save.key);
      try {
        const first = await fetch(`${API}${path}`, { ...init, headers });
        if (save && (await answerLeavesOpen(first))) save.lost();
        return first;
      } catch (err) {
        save?.lost();
        throw err;
      }
    });
    // An answer can be read once; two joined callers each need their own. Reads are never joined.
    response = method === "GET" ? answer : answer.clone();
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw networkError();
  }
  if (response.ok) return response;

  const error = await toApiError(response);
  // Expired or revoked token: back to login instead of a broken page.
  if (response.status === 401 && token && typeof window !== "undefined") {
    clearSession();
    if (!redirectToHubLogin({ expired: true })) window.location.replace(`${BASE_PATH}/login?expired=1`);
  }
  throw error;
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init);
  const body = await response.json();
  return body.data as T;
}

// --------------------------------------------------------------- auth

export async function login(email: string, password: string, clinicId?: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(clinicId ? { email, password, clinic_id: clinicId } : { email, password }),
    });
  } catch {
    throw networkError();
  }
  if (!response.ok) {
    const error = await toApiError(response);
    if (response.status === 401) error.message = "Incorrect email or password.";
    throw error;
  }
  const body = await response.json();
  const token = body?.data?.access_token;
  if (typeof token !== "string" || !token) {
    throw new ApiError("The server did not return a session. Please try again.", response.status);
  }
  return token;
}

export interface Me {
  user: { id?: string; first_name?: string | null; last_name?: string | null; email: string };
  /** code is the Patient ID prefix (clinics.code). */
  clinic: { name: string; code?: string | null } | null;
  /** Capability key to scope ("none", "own" or "all"). */
  capabilities?: Record<string, string>;
}

export function can(me: Me | null, capability: string): boolean {
  const scope = me?.capabilities?.[capability];
  return !!scope && scope !== "none";
}

export function fetchMe(): Promise<Me> {
  return json<Me>("/auth/me");
}

// --------------------------------------------------------------- exercises

// Map backend exercise fields to the frontend model.
export function mapBackendExerciseToFrontend(be: Record<string, unknown>): Exercise {
  return {
    id: String(be.id),
    name: String(be.title ?? ""),
    // Joint/Region categories when the exercise has them (EL-D-005), else
    // the older free-text body part.
    bodyPart: regionLabel(be.categories) || ((be.body_part as string) || "").trim() || "Other",
    condition: (be.condition as string) || "General Recovery",
    instructions: (be.description as string) || "",
    sets: (be.sets as number) || 3,
    reps: (be.reps as number) || 10,
    hold: (be.hold as number) || 0,
    frequency: (be.frequency as string) || "Daily",
    isFree: Boolean(be.is_free),
    // The API splits the stored media link into a picture and a demo video
    // (EL-D-003); a video link is never used as an image source.
    videoUrl: (be.demo_video_url as string) || "",
    imageUrl: (be.image_url as string) || "",
    images: mapImages(be.images),
    photos: mapPhotos(be.photos),
    isGlobal: be.clinic_id == null,
    categoryIds: Array.isArray(be.categories)
      ? be.categories.filter((c) => c && typeof c.id === "string").map((c) => c.id as string)
      : [],
    rxMode:
      be.rx_mode === "BLOCKED" || be.rx_mode === "CAREGIVER" || be.rx_mode === "HIDDEN"
        ? (be.rx_mode as RxMode)
        : "PATIENT",
    requiresSide: be.requires_side === true,
  };
}

function mapImages(raw: unknown): GenderImages {
  const value = (raw ?? {}) as Record<string, unknown>;
  return {
    male: typeof value.male === "string" ? value.male : undefined,
    female: typeof value.female === "string" ? value.female : undefined,
  };
}

function regionLabel(raw: unknown): string {
  if (!Array.isArray(raw)) return "";
  return raw
    .filter((c) => c && c.group_key === "joint_region" && typeof c.name === "string")
    .map((c) => c.name as string)
    .join(", ");
}

function mapPhotos(raw: unknown): ExercisePhoto[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter(
      (p): p is { angle: PhotoAngle; updated_at: string } =>
        !!p && (p.angle === "front" || p.angle === "side") && typeof p.updated_at === "string"
    )
    .map((p) => ({ angle: p.angle, updatedAt: p.updated_at }));
}

// --------------------------------------------------------------- exercise photos

/** The photo as a blob URL. The endpoint needs the login token, so a plain
 * <img src> cannot load it. The caller revokes the URL when done. */
export async function fetchExercisePhoto(exerciseId: string, angle: PhotoAngle): Promise<string> {
  const response = await request(`/exercises/${encodeURIComponent(exerciseId)}/photos/${angle}`);
  return URL.createObjectURL(await response.blob());
}

export async function uploadExercisePhoto(
  exerciseId: string,
  angle: PhotoAngle,
  file: File
): Promise<ExercisePhoto> {
  const form = new FormData();
  form.append("file", file);
  const data = await json<{ angle: PhotoAngle; updated_at: string }>(
    `/exercises/${encodeURIComponent(exerciseId)}/photos/${angle}`,
    { method: "PUT", body: form }
  );
  return { angle: data.angle, updatedAt: data.updated_at };
}

export async function deleteExercisePhoto(exerciseId: string, angle: PhotoAngle): Promise<void> {
  await request(`/exercises/${encodeURIComponent(exerciseId)}/photos/${angle}`, { method: "DELETE" });
}

export interface ExercisePage {
  items: Exercise[];
  total: number;
}

/**
 * One page of exercises, ordered head to toe by the backend. The library
 * loads pages as the user scrolls, so it works for thousands of exercises.
 */
export async function fetchExercises(
  opts: { search?: string; categories?: string[]; page?: number; pageSize?: number },
  signal?: AbortSignal
): Promise<ExercisePage> {
  const params = new URLSearchParams({
    page: String(opts.page ?? 1),
    page_size: String(opts.pageSize ?? 30),
  });
  if (opts.search) params.set("search", opts.search);
  // Category ids (EL-D-005): any value inside a group, every group across.
  for (const id of opts.categories ?? []) params.append("category", id);
  const response = await request(`/exercises?${params}`, { signal });
  const body = await response.json();
  const items = ((body.data as Record<string, unknown>[]) || []).map(mapBackendExerciseToFrontend);
  const total = typeof body.meta?.total === "number" ? body.meta.total : items.length;
  return { items, total };
}

export interface CategoryValue {
  id: string;
  name: string;
  /** Exercises the clinic can see (its own and global) that carry it. */
  count: number;
  /** Category values only: the domain it belongs to (EL-D-012). */
  parent_id?: string;
}

export interface CategoryGroup {
  key: string;
  label: string;
  values: CategoryValue[];
}

/** Replace an exercise's categories. Only the clinic's own exercises; a
 * global one gives 403 (EL-D-008). Returns the updated exercise. */
export async function updateExerciseCategories(exerciseId: string, categoryIds: string[]): Promise<Exercise> {
  const be = await json<Record<string, unknown>>(`/exercises/${encodeURIComponent(exerciseId)}`, {
    method: "PUT",
    body: JSON.stringify({ category_ids: categoryIds }),
  });
  return mapBackendExerciseToFrontend(be);
}

/** Every category group, in panel order, with counts (EL-D-005). */
export async function fetchCategories(): Promise<CategoryGroup[]> {
  return (await json<CategoryGroup[]>("/exercises/categories")) || [];
}

// --------------------------------------------------------------- patients

export const PATIENT_PAGE_SIZE = 20;

/** The newest patients, or those matching the text, with how many match (EL-D-028). */
export async function searchPatients(text: string, signal?: AbortSignal): Promise<PatientPage> {
  const params = new URLSearchParams();
  const term = searchTerm(text);
  if (term) params.set("search", term);
  params.set("page", "1");
  params.set("page_size", String(PATIENT_PAGE_SIZE));
  params.set("sort", "created");
  params.set("order", "desc");
  const response = await request(`/patients?${params}`, { signal });
  const body = await response.json();
  const patients = (body.data as Patient[]) || [];
  const total = typeof body.meta?.total === "number" ? body.meta.total : patients.length;
  return { patients, total };
}

/** One patient of this clinic, for the patient the CRM opened the library for. */
export async function fetchPatient(id: string): Promise<Patient> {
  return json<Patient>(`/patients/${encodeURIComponent(id)}`);
}

export function createPatient(patient: {
  first_name: string;
  last_name: string;
  /** The API needs an age or a date of birth. */
  age?: number;
  date_of_birth?: string;
  phone?: string;
  gender?: PatientGender;
}): Promise<Patient> {
  return json<Patient>("/patients", { method: "POST", body: JSON.stringify(patient) });
}

// --------------------------------------------------------------- prescriptions

export interface PrescriptionItemPayload {
  exercise_id: string;
  sets: number;
  reps: number;
  hold: number;
  frequency: string;
  note?: string;
  side?: Side;
}

export async function fetchPrescriptions(patientId: string): Promise<SavedPrescription[]> {
  const params = new URLSearchParams({ patient_id: patientId, page_size: "50" });
  const data = (await json<SavedPrescription[]>(`/prescriptions?${params}`)) || [];
  return [...data].sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export function createPrescription(prescription: {
  patient_id: string;
  physio_notes?: string;
  status?: string;
  items: PrescriptionItemPayload[];
}): Promise<SavedPrescription> {
  return json<SavedPrescription>("/prescriptions", {
    method: "POST",
    body: JSON.stringify(prescription),
  });
}

export function updatePrescription(
  id: string,
  patch: { physio_notes?: string; status?: string; items?: PrescriptionItemPayload[] }
): Promise<SavedPrescription> {
  return json<SavedPrescription>(`/prescriptions/${id}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export interface NoteSuggestions {
  notes: string[];
  guidance: string[];
}

/** Phrases this clinic already wrote, most used first. */
export async function fetchNoteSuggestions(): Promise<NoteSuggestions> {
  const data = await json<NoteSuggestions>("/prescriptions/note-suggestions");
  return { notes: data?.notes ?? [], guidance: data?.guidance ?? [] };
}

/**
 * Build the PDF on the server, then fetch it with the session (the download
 * endpoint needs auth, so a plain link cannot be used).
 */
export async function downloadPrescriptionPDF(
  id: string
): Promise<{ blob: Blob; filename: string; whatsappLink: string }> {
  const meta = await json<{ filename?: string; whatsapp_link?: string }>(`/prescriptions/${id}/pdf`, {
    method: "POST",
  });
  const response = await request(`/prescriptions/${id}/pdf/download`);
  const blob = await response.blob();
  const filename =
    filenameFromDisposition(response.headers.get("Content-Disposition")) || meta?.filename || "Prescription.pdf";
  return { blob, filename, whatsappLink: whatsAppLink(meta?.whatsapp_link) };
}

/**
 * wa.me link for the prescription message (EL-3). The backend builds it from
 * the patient's phone with no public link in the text (L-4). Without a usable
 * number WhatsApp opens its contact picker instead.
 */
export function whatsAppLink(raw: string | undefined): string {
  if (!raw) return "";
  try {
    const url = new URL(raw);
    if (url.hostname !== "wa.me") return "";
    const digits = url.pathname.replace(/\D/g, "");
    // The backend sends the full E.164 digits, or none at all (WhatsApp then asks who to send to).
    if (digits.length < 8) return `https://wa.me/${url.search}`;
    return url.toString();
  } catch {
    return "";
  }
}

/** Save a blob under a file name (direct download, no new tab). */
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// ------------------------------------- saved lists, "templates" in the API (EL-D-009, EL-D-027)

export interface TemplateItem {
  id: string;
  exercise_id: string;
  position: number;
  sets: number;
  reps: number;
  hold: number;
  frequency: string;
  note: string | null;
  exercise: Record<string, unknown> | null;
}

export interface ExerciseTemplate {
  id: string;
  clinic_id: string | null;
  name: string;
  description: string | null;
  is_global: boolean;
  created_at: string;
  updated_at: string;
  items: TemplateItem[];
}

export interface TemplatePayload {
  name: string;
  description?: string;
  items: PrescriptionItemPayload[];
}

export async function fetchTemplates(): Promise<ExerciseTemplate[]> {
  return (await json<ExerciseTemplate[]>("/exercise-templates")) || [];
}

export function createTemplate(template: TemplatePayload): Promise<ExerciseTemplate> {
  return json<ExerciseTemplate>("/exercise-templates", {
    method: "POST",
    body: JSON.stringify(template),
  });
}

/** Replace a list's name, description and exercises. */
export function updateTemplate(id: string, template: TemplatePayload): Promise<ExerciseTemplate> {
  return json<ExerciseTemplate>(`/exercise-templates/${id}`, {
    method: "PUT",
    body: JSON.stringify(template),
  });
}

export async function deleteTemplate(id: string): Promise<void> {
  await request(`/exercise-templates/${id}`, { method: "DELETE" });
}

// --------------------------------------------------------------- ready lists (EL-D-021)

export interface ConditionListSummary {
  key: string;
  name: string;
  specialty: string;
  phases: { order: number; name: string; timing: string | null; exercise_count: number }[];
}

/** Texts with several points have one point per line. */
export interface ConditionPhase {
  order: number;
  name: string;
  timing: string | null;
  goals: string | null;
  start_when: string | null;
  move_on_when: string | null;
  precautions: string | null;
  items: TemplateItem[];
  /** Exercises of the list that the library no longer offers. */
  left_out: number;
}

export interface ConditionList {
  key: string;
  name: string;
  specialty: string;
  version: number;
  summary: string | null;
  red_flags: string | null;
  sources: { title: string; organisation: string | null; year: number | null; url: string | null }[];
  phases: ConditionPhase[];
}

export async function fetchConditionLists(): Promise<ConditionListSummary[]> {
  return (await json<ConditionListSummary[]>("/condition-lists")) || [];
}

export function fetchConditionList(key: string): Promise<ConditionList> {
  return json<ConditionList>(`/condition-lists/${encodeURIComponent(key)}`);
}
