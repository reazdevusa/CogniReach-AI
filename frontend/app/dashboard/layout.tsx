import { AccountBanners } from "@/components/account-banners";
import { AuthGate } from "@/components/auth-gate";
import { Sidebar } from "@/components/sidebar";
import { Topbar } from "@/components/topbar";
import { I18nProvider } from "@/lib/i18n";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <I18nProvider>
      <AuthGate>
        <div className="min-h-screen bg-void">
          <div className="pointer-events-none fixed inset-0 bg-radial-fade" />
          <Sidebar />
          <main className="relative ml-60 min-h-screen">
            <Topbar />
            <div className="pt-[4.5rem]">
              <AccountBanners />
            </div>
            <div className="p-8">{children}</div>
          </main>
        </div>
      </AuthGate>
    </I18nProvider>
  );
}
