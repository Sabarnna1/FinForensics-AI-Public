import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  other: { "finforensics-release": process.env.FINFORENSICS_FRONTEND_MODE || "local" },
  title: "FinForensics AI · Forensic Intelligence",
  description: "A forensic research workspace for Indian listed companies and IPO candidates.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
