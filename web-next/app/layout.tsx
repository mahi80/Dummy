import type { Metadata, Viewport } from "next";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/figtree";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Agri & SME Lending", template: "%s · Agri & SME Lending" },
  description: "A simulated bank's lending desk for farmers, dairies, shops and small firms.",
  icons: { icon: "/favicon.svg" },
};

export const viewport: Viewport = { themeColor: "#1e6b3c", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN">
      <body className="min-h-dvh antialiased">{children}</body>
    </html>
  );
}
