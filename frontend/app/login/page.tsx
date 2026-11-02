"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { AuthForm } from "../../components/AuthForm";
import { useLogin } from "../../lib/auth";

export default function LoginPage() {
  const login = useLogin();
  const router = useRouter();

  // Set by the api layer when a mid-session 401 bounces the user here. Read from
  // the URL directly (not useSearchParams) so no Suspense boundary is needed
  // under the static export.
  const expired =
    typeof window !== "undefined" &&
    new URLSearchParams(window.location.search).get("expired") === "1";

  return (
    <AuthForm
      title="Log in"
      submitLabel="Log in"
      notice={expired ? "Your session expired. Please log in again." : undefined}
      onSubmit={async (email, password) => {
        await login.mutateAsync({ email, password });
        router.replace("/dashboard");
      }}
      footer={<>No account? <Link href="/register">Register</Link></>}
    />
  );
}
