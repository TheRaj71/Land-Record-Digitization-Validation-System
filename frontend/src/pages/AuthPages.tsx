import { SignIn, SignUp } from '@clerk/react';
import { FileText, ShieldCheck } from 'lucide-react';

function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-[#F7F8F5] lg:flex-row">
      {/* Left institutional panel */}
      <div className="flex flex-col justify-between bg-[#174C3C] p-8 text-white lg:w-[440px] lg:p-12">
        <div>
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-white/15">
              <FileText className="h-5 w-5 text-white" />
            </div>
            <div>
              <div className="text-base font-semibold tracking-tight">BhumiSetu</div>
              <div className="text-xs text-white/75">Land Records Digitisation &amp; Verification</div>
            </div>
          </div>

          <h1 className="mt-10 text-2xl font-semibold leading-snug tracking-tight text-white">
            {title}
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-white/80">{subtitle}</p>
        </div>

        <div className="mt-10 rounded-lg border border-white/15 bg-white/10 p-4 text-xs text-white/85">
          <div className="flex items-center gap-2 font-semibold text-white">
            <ShieldCheck className="h-4 w-4" />
            Institutional Grade Verification
          </div>
          <p className="mt-1.5 leading-relaxed text-white/75">
            Every uploaded deed, Record of Rights, and encumbrance certificate is processed with
            immutable audit logging and officer-reviewed validation.
          </p>
        </div>
      </div>

      {/* Right Clerk auth widget */}
      <div className="flex flex-1 items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-md">{children}</div>
      </div>
    </div>
  );
}

export function LoginPage() {
  return (
    <AuthLayout
      title="Sign in to Land Records Portal"
      subtitle="Access your digitized land documents, track verification status, and submit official requests."
    >
      <SignIn
        routing="path"
        path="/sign-in"
        signUpUrl="/sign-up"
        appearance={{
          elements: {
            rootBox: 'w-full',
            card: 'shadow-none border border-[#E5EAE5] rounded-[10px]',
            formButtonPrimary: 'bg-[#174C3C] hover:bg-[#103B2E]',
          },
        }}
      />
    </AuthLayout>
  );
}

export function SignUpPage() {
  return (
    <AuthLayout
      title="Create a Citizen Account"
      subtitle="Register to upload land records, monitor OCR extraction, and verify parcel ownership."
    >
      <SignUp
        routing="path"
        path="/sign-up"
        signInUrl="/sign-in"
        appearance={{
          elements: {
            rootBox: 'w-full',
            card: 'shadow-none border border-[#E5EAE5] rounded-[10px]',
            formButtonPrimary: 'bg-[#174C3C] hover:bg-[#103B2E]',
          },
        }}
      />
    </AuthLayout>
  );
}

export function MissingClerkConfigPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F7F8F5] p-6">
      <div className="max-w-lg rounded-[10px] border border-[#E5EAE5] bg-white p-8">
        <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-lg bg-[#E8EFE9] text-[#174C3C]">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <h1 className="text-lg font-semibold text-[#202923]">
          Clerk Publishable Key Required
        </h1>
        <p className="mt-2 text-sm leading-relaxed text-[#758078]">
          The frontend is configured to authenticate via Clerk JWTs matching the Django{' '}
          <code className="rounded bg-[#F7F8F5] px-1.5 py-0.5 text-xs text-[#202923]">
            ClerkJWTAuthentication
          </code>{' '}
          backend. Add your Clerk key to{' '}
          <code className="rounded bg-[#F7F8F5] px-1.5 py-0.5 text-xs text-[#202923]">
            frontend/.env
          </code>{' '}
          and restart Vite:
        </p>
        <pre className="mt-4 overflow-x-auto rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-3 text-xs text-[#202923]">
          VITE_CLERK_PUBLISHABLE_KEY=pk_test_...
        </pre>
      </div>
    </div>
  );
}
