/**
 * Error wording and redirects shared by the tool apps' API layers. Same file
 * in exercise-library, posture-tool and psychosocial; keep the copies identical.
 */
import { toolUrl } from './hub';

/** D-045: the account still has a temporary password; the CRM shows the forced screen. */
export const PASSWORD_CHANGE_REQUIRED_CODE = 'PASSWORD_CHANGE_REQUIRED';

/** AUTH-b: the clinic asks for two-step sign-in and it is not on yet; the CRM shows the setup screen. */
export const TWO_STEP_SETUP_REQUIRED_CODE = 'TWO_STEP_SETUP_REQUIRED';

export const PERMISSION_DENIED_MESSAGE = 'You do not have permission for this action.';

/** 403 PRODUCT_NOT_ENTITLED: only AV can switch a tool on (Control Center), so a clinic admin cannot fix it. */
export const PRODUCT_NOT_ENTITLED_CODE = 'PRODUCT_NOT_ENTITLED';
export const TOOL_NOT_ENABLED_MESSAGE = 'This tool is not enabled for your clinic. Contact AV support.';

/** The backend's raw capability text ("Missing required capability: documents.upload"). */
export function isRawCapabilityMessage(message: string | null | undefined): boolean {
  return typeof message === 'string' && /missing required capability/i.test(message);
}

/**
 * Message to show for a 403: "not enabled, contact AV support" for a tool the clinic does not have,
 * the generic sentence when the backend sent a raw capability key.
 */
export function permissionSafeMessage(status: number, message: string | undefined, code?: string | null): string | undefined {
  if (status === 403 && code === PRODUCT_NOT_ENTITLED_CODE) return TOOL_NOT_ENABLED_MESSAGE;
  if (status === 403 && isRawCapabilityMessage(message)) return PERMISSION_DENIED_MESSAGE;
  return message;
}

/**
 * 403 PASSWORD_CHANGE_REQUIRED or 403 TWO_STEP_SETUP_REQUIRED: send the user to
 * the CRM, which holds the change-password and two-step setup screens.
 */
export function handlePasswordChangeRequired(status: number, code: string | null | undefined): boolean {
  if (status !== 403 || (code !== PASSWORD_CHANGE_REQUIRED_CODE && code !== TWO_STEP_SETUP_REQUIRED_CODE)) return false;
  const crm = toolUrl('crm');
  // A full page load on purpose: the CRM is another app of the hub.
  if (crm && typeof window !== 'undefined') window.location.assign(crm);
  return true;
}
