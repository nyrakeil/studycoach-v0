// studycoach-frontend/lib/demo.ts

export const DEMO_COOKIE = "sc_demo";

export function isDemoEnabledInBrowser(): boolean {
  if (typeof document === "undefined") return false;
  return document.cookie.split(";").some((c) => c.trim().startsWith(`${DEMO_COOKIE}=1`));
}

export function enableDemoModeCookie() {
  if (typeof document === "undefined") return;
  document.cookie = `${DEMO_COOKIE}=1; Path=/; SameSite=Lax`;
}

export function disableDemoModeCookie() {
  if (typeof document === "undefined") return;
  document.cookie = `${DEMO_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`;
}
