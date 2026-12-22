import type { Metadata, Viewport } from "next";
import { Inter, Space_Grotesk } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const text = Inter({ subsets: ["latin"], variable: "--text" });
const display = Space_Grotesk({ subsets: ["latin"], variable: "--display" });
export const REPO = "https://github.com/Krishjain52/traceproof";
const about = "An AI agent investigates suspicious bank accounts while separate code checks its facts. A blind test shows whether it beats an ordinary fraud model.";

export const metadata: Metadata = {
  metadataBase: new URL("https://traceproof-theta.vercel.app"),
  title: { default: "TraceProof: can an AI agent investigate fraud?", template: "%s · TraceProof" },
  description: about,
  openGraph: { title: "Can an AI agent be trusted to investigate fraud?", description: about, type: "website" },
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${text.variable} ${display.variable}`}>
      <body>
        <a className="skip" href="#main">Skip to content</a>
        <header className="top">
          <Link href="/" className="brand">TraceProof</Link>
          <nav aria-label="Main">
            <Link href="/cases/">Cases</Link><Link href="/results/">Results</Link><Link href="/how/">Method</Link><a href={REPO}>GitHub</a>
          </nav>
        </header>
        <main id="main">{children}</main>
        <footer>
          <p><b>TraceProof</b> is a research project by Krish Jain. It is not a product.</p>
          <p>The bank accounts and payments shown here are synthetic, from IBM’s AMLworld dataset. No real person appears.</p>
          <p><a href={REPO}>Code and full results on GitHub</a></p>
        </footer>
      </body>
    </html>
  );
}
