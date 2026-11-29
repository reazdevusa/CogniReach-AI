import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CogniReach AI — Autonomous B2B Outreach Intelligence",
  description:
    "A 4-agent cognitive engine that scrapes, reasons, and writes verified 1-to-1 outreach — with enterprise-grade safety controls.",
};

const themeInit = `try{var t=localStorage.getItem('cr-theme');document.documentElement.dataset.theme=(t==='light'||t==='slate'||t==='midnight')?t:'light';}catch(e){document.documentElement.dataset.theme='light';}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInit }} />
      </head>
      <body className="min-h-screen bg-void font-sans text-zinc-100 antialiased" suppressHydrationWarning>
        {children}
      </body>
    </html>
  );
}
