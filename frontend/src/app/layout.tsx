import type { Metadata } from "next";
import { Bricolage_Grotesque, DM_Sans } from "next/font/google";
import "./globals.css";
import Navbar from "@/components/Navbar";
import FloatingChatWidget from "@/components/FloatingChatWidget";
import { PinnedPapersProvider } from "@/lib/pinned-context";

const bricolage = Bricolage_Grotesque({
  subsets: ["latin"],
  variable: "--font-bricolage",
  weight: ["500", "600", "700", "800"],
});

const dmSans = DM_Sans({
  subsets: ["latin"],
  variable: "--font-dm-sans",
  weight: ["400", "500", "600", "700"],
});

export const metadata: Metadata = {
  title: "ResearchMate",
  description:
    "Temukan tren penelitian Ilmu Komputer, eksplorasi jurnal terpercaya, dan konsultasikan ide risetmu bersama Rema di ResearchMate.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="id" className={`${bricolage.variable} ${dmSans.variable}`}>
      <body className="min-h-screen bg-[#fffbf4] text-slate-900 antialiased">
        <PinnedPapersProvider>
          <div className="flex min-h-screen flex-col">
            <Navbar />
            <main className="flex-1">{children}</main>
            <FloatingChatWidget />
            <footer className="bg-[#2d5af7] py-6 text-white">
              <div className="mx-auto flex max-w-6xl items-center justify-center px-4 text-xs text-blue-100 sm:px-6">
                © {new Date().getFullYear()}{" "}
                <span className="font-display mx-1 font-semibold text-white">ResearchMate</span>. Seluruh hak cipta dilindungi.
              </div>
            </footer>
          </div>
        </PinnedPapersProvider>
      </body>
    </html>
  );
}
