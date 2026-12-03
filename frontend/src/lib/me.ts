import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import type { Me, Permissions } from "./types";

// One shared /auth/me request for the whole app, refreshed when the login/role/token changes.
let cache: Promise<Me> | null = null;
function load(): Promise<Me> {
  if (!cache) cache = api.me().catch((e) => { cache = null; throw e; });
  return cache;
}
if (typeof window !== "undefined") window.addEventListener("nextclass-auth", () => { cache = null; });

export function useMe() {
  const [me, setMe] = useState<Me | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let alive = true;
    const run = () => {
      setLoading(true);
      load().then((m) => { if (alive) { setMe(m); setErr(null); setStatus(null); } })
        .catch((e) => { if (alive) { setMe(null); setErr(e.message ?? String(e)); setStatus(e instanceof ApiError ? e.status : 0); } })
        .finally(() => { if (alive) setLoading(false); });
    };
    run();
    const onAuth = () => { cache = null; run(); };
    window.addEventListener("nextclass-auth", onAuth);
    return () => { alive = false; window.removeEventListener("nextclass-auth", onAuth); };
  }, []);
  return { me, err, status, loading, needsLogin: status === 401 };
}

const NONE: Permissions = { manage_data: false, generate_schedule: false, apply_ai: false, restore_version: false, manage_share: false, view_audit: false, manage_users: false, export_formats: [], analytics_sections: [] };

/** UI mirror of the backend permissions. Hiding a button is convenience only: the backend checks every request. */
export function usePerms(): Permissions & { loaded: boolean; isAdmin: boolean } {
  const { me } = useMe();
  return { ...(me?.permissions ?? NONE), loaded: !!me, isAdmin: me?.role === "admin" };
}
