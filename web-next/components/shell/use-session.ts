"use client";
import useSWR from "swr";
import { session, type Session } from "@/lib/api";
import { post } from "@/lib/api";

export function useSession() {
  const { data, mutate } = useSWR<Session>("/api/session", () => session(true), { revalidateOnFocus: false });
  return { session: data, refresh: mutate };
}

export async function signOut() {
  await post("/api/logout");
  window.location.href = "/login";
}
