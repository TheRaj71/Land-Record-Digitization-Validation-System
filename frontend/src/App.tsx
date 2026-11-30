import { ClerkProvider, useAuth } from '@clerk/react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProfileProvider, useAppAuth } from './contexts/AuthContext';
import { AppShell } from './components/layout/AppShell';
import { ErrorBanner, LoadingState } from './components/ui/States';
import { LoginPage, MissingClerkConfigPage, SignUpPage } from './pages/AuthPages';
import { DashboardPage } from './pages/DashboardPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { UploadDocumentPage } from './pages/UploadDocumentPage';
import { OcrProcessingPage } from './pages/OcrProcessingPage';
import { VerificationQueuePage } from './pages/VerificationQueuePage';
import { CaseReviewPage } from './pages/CaseReviewPage';
import { ComplaintsPage } from './pages/ComplaintsPage';
import { SubmitComplaintPage } from './pages/SubmitComplaintPage';
import { AiAssistantPage } from './pages/AiAssistantPage';
import { ParcelsPage } from './pages/ParcelsPage';
import { AdminUsersPage } from './pages/AdminUsersPage';
import { AdminActivityPage } from './pages/AdminActivityPage';

const CLERK_PUBLISHABLE_KEY = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY as string | undefined;

function ProtectedLayout() {
  const { isLoaded, isSignedIn } = useAuth();
  const { isLoadingProfile, profileError, refreshProfile, signOut } = useAppAuth();

  if (!isLoaded) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F8F5] p-6">
        <LoadingState message="Initializing authentication..." />
      </div>
    );
  }

  if (!isSignedIn) {
    return <Navigate to="/sign-in" replace />;
  }

  if (isLoadingProfile) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F8F5] p-6">
        <LoadingState message="Verifying institutional session..." />
      </div>
    );
  }

  if (profileError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F8F5] p-6">
        <div className="w-full max-w-md space-y-4">
          <ErrorBanner message={profileError} onRetry={() => void refreshProfile()} />
          <div className="text-center">
            <button
              type="button"
              onClick={() => void signOut()}
              className="text-xs font-medium text-[#758078] underline hover:text-[#202923]"
            >
              Sign out and switch account
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/upload" element={<UploadDocumentPage />} />
        <Route path="/ocr" element={<OcrProcessingPage />} />
        <Route path="/queue" element={<VerificationQueuePage />} />
        <Route path="/parcels" element={<ParcelsPage />} />
        <Route path="/cases/:caseId" element={<CaseReviewPage />} />
        <Route path="/complaints" element={<ComplaintsPage />} />
        <Route path="/complaints/new" element={<SubmitComplaintPage />} />
        <Route path="/ai-assistant" element={<AiAssistantPage />} />
        <Route path="/admin/users" element={<AdminUsersPage />} />
        <Route path="/admin/activity" element={<AdminActivityPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  );
}

export function App() {
  if (!CLERK_PUBLISHABLE_KEY) {
    return <MissingClerkConfigPage />;
  }

  return (
    <ClerkProvider publishableKey={CLERK_PUBLISHABLE_KEY}>
      <BrowserRouter>
        <AuthProfileProvider>
          <Routes>
            <Route path="/sign-in/*" element={<LoginPage />} />
            <Route path="/sign-up/*" element={<SignUpPage />} />
            <Route path="/*" element={<ProtectedLayout />} />
          </Routes>
        </AuthProfileProvider>
      </BrowserRouter>
    </ClerkProvider>
  );
}

export default App;
