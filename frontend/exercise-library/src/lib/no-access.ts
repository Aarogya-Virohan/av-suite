import { TOOL_NAMES } from "@/lib/tool-names";
import {
  PASSWORD_CHANGE_REQUIRED_CODE,
  PRODUCT_NOT_ENTITLED_CODE,
  TOOL_NOT_ENABLED_MESSAGE,
  TWO_STEP_SETUP_REQUIRED_CODE,
} from "@/lib/api-errors";
import { SUSPENDED_CODE } from "@/lib/suspended";

export interface NoAccess {
  title: string;
  text: string;
}

/** These 403s have their own screen, so they are not "no access". */
const OTHER_SCREENS = [PASSWORD_CHANGE_REQUIRED_CODE, TWO_STEP_SETUP_REQUIRED_CODE, SUSPENDED_CODE];

/** What to show when the server refuses the exercises, or null for a real load error (LIVE-D19). */
export function noAccess(error: { status: number; code?: string }): NoAccess | null {
  if (error.status !== 403 || (error.code && OTHER_SCREENS.includes(error.code))) return null;
  if (error.code === PRODUCT_NOT_ENTITLED_CODE) {
    return { title: `${TOOL_NAMES.exercises} is not switched on`, text: TOOL_NOT_ENABLED_MESSAGE };
  }
  return { title: "Not part of your access", text: `You don't have access to the ${TOOL_NAMES.exercises}. Ask your admin.` };
}
