"use client";
import { useEffect } from "react";
import useSWR, { mutate as globalMutate } from "swr";
import { post, session, type Session } from "@/lib/api";

export function useSession() {
  const { data, mutate } = useSWR<Session>("/api/session", () => session(true), { revalidateOnFocus: true });

  // A signed-in page that comes back from the browser's back/forward cache after signing
  // out (or after the session expired) must not stay on screen: check again, and leave.
  useEffect(() => {
    const check = async (e?: PageTransitionEvent) => {
      if (e && !e.persisted) return;
      const now = await session(true).catch(() => null);
      if (!now?.user) window.location.replace("/login");
      else mutate(now, { revalidate: false });
    };
    const onShow = (e: PageTransitionEvent) => void check(e);
    const onVisible = () => document.visibilityState === "visible" && void check();
    window.addEventListener("pageshow", onShow);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener("pageshow", onShow);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [mutate]);

  useEffect(() => {
    if (data && !data.user) window.location.replace("/login");
  }, [data]);

  return { session: data, refresh: mutate };
}

export async function signOut() {
  await post("/api/logout").catch(() => undefined);
  // Forget every cached page, and replace this entry so "back" cannot return to it.
  await globalMutate(() => true, undefined, { revalidate: false });
  window.location.replace("/login");
}
