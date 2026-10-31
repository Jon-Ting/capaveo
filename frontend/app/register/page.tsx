"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { AuthForm } from "../../components/AuthForm";
import { useLogin, useRegister } from "../../lib/auth";
import { browserTimeZone } from "../../lib/timezone";

export default function RegisterPage() {
  const register = useRegister();
  const login = useLogin();
  const router = useRouter();

  return (
    <AuthForm
      title="Create account"
      submitLabel="Register"
      mode="register"
      onSubmit={async (email, password) => {
        await register.mutateAsync({ email, password, timezone: browserTimeZone() });
        await login.mutateAsync({ email, password });
        router.replace("/dashboard");
      }}
      footer={<>Have an account? <Link href="/login">Log in</Link></>}
    />
  );
}
