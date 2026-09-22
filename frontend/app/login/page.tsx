"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { AuthForm } from "../../components/AuthForm";
import { useLogin } from "../../lib/auth";

export default function LoginPage() {
  const login = useLogin();
  const router = useRouter();

  return (
    <AuthForm
      title="Log in"
      submitLabel="Log in"
      onSubmit={async (email, password) => {
        await login.mutateAsync({ email, password });
        router.replace("/dashboard");
      }}
      footer={<>No account? <Link href="/register">Register</Link></>}
    />
  );
}
