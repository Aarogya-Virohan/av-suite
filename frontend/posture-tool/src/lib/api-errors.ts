/**
 * Error wording and redirects shared by the tool apps' API layers. Same file
 * in exercise-library, posture-tool and psychosocial; keep the copies identical.
 */
import { toolUrl } from './hub';

/** D-045: the account still has a temporary password; the CRM shows the forced screen. */
export const PASSWORD_CHANGE_REQUIRED_CODE = 'PASSWORD_CHANGE_REQUIRED';

export const PERMISSION_DENIED_MESSAGE = 'You do not have permission for this action.';

/** The backend's raw capability text ("Missing required capability: documents.upload"). */
export function isRawCapabilityMessage(message: string | null | undefined): boolean {
  return typeof message === 'string' && /missing required capability/i.test(message);
}

/** Message to show for a 403: the generic sentence when the backend sent a raw capability key. */
export function permissionSafeMessage(status: number, message: string | undefined): string | undefined {
  if (status === 403 && isRawCapabilityMessage(message)) return PERMISSION_DENIED_MESSAGE;
  return message;
}

/** 403 PASSWORD_CHANGE_REQUIRED: send the user to the CRM, which holds the change-password screen. */
export function handlePasswordChangeRequired(status: number, code: string | null | undefined): boolean {
  if (status !== 403 || code !== PASSWORD_CHANGE_REQUIRED_CODE) return false;
  const crm = toolUrl('crm');
  // A full page load on purpose: the CRM is another app of the hub.
  if (crm && typeof window !== 'undefined') window.location.assign(crm);
  return true;
}
